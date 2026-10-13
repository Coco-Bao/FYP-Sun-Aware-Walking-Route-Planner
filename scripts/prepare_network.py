"""Prepare a versioned network with 3D junctions and explicit validation metadata."""
import argparse
from dataclasses import replace
from datetime import datetime
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from sunroute.config import PrepareConfig
from sunroute.contracts import ContractError
from sunroute.network.io import write_package
from sunroute.network.normalize import normalize
from sunroute.network.readers import read_source
from sunroute.network.topology import load_reviewed_connections, refine_topology
from sunroute.network.graph import DirectedMultiGraph


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "config/study-area.json")
    parser.add_argument("--data-root", type=Path, required=True, help="parent containing 3D_Pedestrian_Network_FGDB")
    parser.add_argument("--output", type=Path, required=True, help="new directory; existing outputs are never overwritten")
    parser.add_argument("--source-parts", action="store_true", help="replay batch 1 exact-endpoint draft preparation")
    parser.add_argument("--connections",type=Path,help="source-bound reviewed connection instructions")
    parser.add_argument("--check-time",help="optional ISO timestamp with timezone for access snapshot diagnostics")
    args = parser.parse_args(argv)
    try:
        config = PrepareConfig.load(args.config)
        if args.source_parts:
            config = replace(config,topology_mode="source_parts")
        if args.connections and config.topology_mode != "endpoint_junctions":
            raise ContractError("reviewed connections require endpoint_junctions mode")
        if args.output.resolve().exists() or any(p.name.lower().endswith(".gdb") for p in [args.output.resolve(), *args.output.resolve().parents]):
            raise ContractError("output must be a new directory outside any FileGDB")
        print("Reading source routes and related tables...", file=sys.stderr)
        source = read_source(config, args.data_root)
        prepared = normalize(source.features, settings=config.settings(), source_sha256=source.source_sha256)
        prepared.related_tables = source.related_tables
        if config.topology_mode == "endpoint_junctions":
            reviews = load_reviewed_connections(args.connections,source.source_sha256) if args.connections else []
            prepared = refine_topology(prepared,tolerance_m=config.junction_tolerance_m,reviewed_connections=reviews)
        graph = DirectedMultiGraph(prepared,source.related_tables)
        components = graph.weak_components()
        source.metadata["graph_diagnostics"] = {"weak_components":len(components),
            "largest_component_nodes":len(components[0]) if components else 0,
            "structural_checks_passed":True}
        if args.check_time:
            try:
                when = datetime.fromisoformat(args.check_time)
            except ValueError as error:
                raise ContractError("check-time must be a valid ISO timestamp") from error
            snapshot = graph.snapshot(when)
            source.metadata["access_diagnostics"] = {"timestamp":when.isoformat(),"unknown_policy":"exclude",
                "calendar_supplied":False,"edge_status_counts":snapshot.availability_counts()}
        manifest = write_package(prepared, source, args.output)
    except (ContractError, OSError) as error:
        print(f"Preparation failed: {error}", file=sys.stderr)
        return 2
    print(json.dumps({"network_version": prepared.version, "counts": manifest["counts"],
                      "issue_counts": manifest["issue_counts"], "output": str(args.output.resolve()),
                      "preparation_stage":prepared.preparation_stage,
                      "graph_diagnostics":source.metadata["graph_diagnostics"],
                      "topology_validated": False}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
