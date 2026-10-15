"""Run an explicit plan or deterministic independent node sample on a saved network."""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter

from .contracts import ContractError, ExposureUnavailable
from .evaluation import load_plan, run_experiment, sample_plan, write_experiment
from .exposure_io import load_snapshot
from .network.graph import DirectedMultiGraph
from .network.io import load_package
from .routing.service import RoutingService


def _source_hash():
    root = Path(__file__).resolve().parent
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*.py")):
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
    return digest.hexdigest()


def _git_state():
    root = Path(__file__).resolve().parents[2]
    try:
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, stderr=subprocess.DEVNULL, timeout=5).decode().strip()
        dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=root, stderr=subprocess.DEVNULL, timeout=5).strip())
        return dict(head=head, working_tree_dirty=dirty)
    except (OSError, subprocess.SubprocessError):
        return dict(head=None, working_tree_dirty=None)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--network", type=Path, required=True)
    parser.add_argument("--plan", type=Path, help="version/source-bound explicit OD plan")
    parser.add_argument("--timestamp", help="required for sampling; use separate runs for different instants")
    parser.add_argument("--sample-count", type=int, default=20)
    parser.add_argument("--seed", type=int, default=2601)
    parser.add_argument("--alphas", type=float, nargs="+", default=[0, 1, 2, 5])
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--exposure", type=Path)
    parser.add_argument("--mode", choices=["development", "evaluation"], default="development")
    parser.add_argument("--unknown-policy", choices=["exclude", "error", "allow"], default="exclude")
    parser.add_argument("--output", type=Path, required=True, help="new local output directory")
    args = parser.parse_args(argv)
    if bool(args.plan) == bool(args.timestamp): parser.error("provide exactly one of --plan or --timestamp")
    try:
        if args.output.exists(): raise ContractError("output already exists; choose a new directory")
        setup = {}
        started = perf_counter()
        network = load_package(args.network)
        setup["network_load_and_validation_ms"] = (perf_counter() - started) * 1000
        started = perf_counter()
        graph = DirectedMultiGraph(network, network.related_tables)
        setup["graph_build_ms"] = (perf_counter() - started) * 1000
        started = perf_counter()
        plan = load_plan(args.plan) if args.plan else sample_plan(graph, timestamp=datetime.fromisoformat(args.timestamp), count=args.sample_count, seed=args.seed)
        setup["plan_load_or_sample_ms"] = (perf_counter() - started) * 1000
        started = perf_counter()
        exposure = load_snapshot(args.exposure, network_version=network.version,
            segment_ids=[s.segment_id for s in network.segments], timestamp=plan.timestamp, mode=args.mode) if args.exposure else None
        setup["exposure_load_ms"] = (perf_counter() - started) * 1000 if args.exposure else None
        setup["b_precomputation_ms"] = None
        started = perf_counter()
        availability = graph.snapshot(plan.timestamp, unknown_policy="exclude").availability_counts()
        setup["access_diagnostics_ms"] = (perf_counter() - started) * 1000
        report = run_experiment(RoutingService(graph, exposure_provider=exposure), plan,
                                alphas=args.alphas, repeats=args.repeats, mode=args.mode, unknown_policy=args.unknown_policy)
        provenance = dict(network_version=network.version, source_sha256=network.source_sha256,
            preparation_stage=network.preparation_stage, network_counts=dict(nodes=len(network.nodes), segments=len(network.segments), edges=len(network.edges)),
            network_manifest_sha256=hashlib.sha256((args.network / "manifest.json").read_bytes()).hexdigest(),
            exposure_file_sha256=hashlib.sha256(args.exposure.read_bytes()).hexdigest() if args.exposure else None,
            exposure_version=exposure.exposure_version if exposure else None, coverage=exposure.coverage() if exposure else None,
            availability_counts=availability, holiday_calendar=None, runtime_source_sha256=_source_hash(), git=_git_state(),
            timing_protocol="single process; no cross-query access/provider cache; alpha order rotates by repeat; no discarded warmups")
        write_experiment(report, args.output, setup=setup, provenance=provenance)
        print(json.dumps(dict(status="ok", output=str(args.output), queries=report["summary"]["queries"],
                              checks_passed=report["summary"]["checks_passed"], real_b_validation_complete=False), ensure_ascii=False))
        return 0 if report["summary"]["checks_passed"] else 1
    except ExposureUnavailable as error:
        print(json.dumps(dict(status="exposure_unavailable", message=str(error)), ensure_ascii=False))
        return 2
    except (ContractError, ValueError, OSError) as error:
        print(json.dumps(dict(status="invalid_input", message=str(error)), ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
