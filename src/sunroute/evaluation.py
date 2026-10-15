"""Reproducible OD/alpha experiments, including unsuccessful and incomplete queries."""
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import random
from statistics import mean, median
from time import perf_counter

from .contracts import ContractError, aware_utc
from .exposure_io import _constant, _object
from .routing.service import RoutingRequest, RoutingService


@dataclass(frozen=True)
class ODCase:
    case_id: str
    origin: str
    destination: str

    def __post_init__(self):
        if any(not isinstance(v, str) or not v.strip() for v in (self.case_id, self.origin, self.destination)):
            raise ContractError("OD case fields must be nonempty strings")


@dataclass(frozen=True)
class ExperimentPlan:
    experiment_id: str
    network_version: str
    source_sha256: str
    timestamp: datetime
    role: str
    cases: tuple[ODCase, ...]
    sampling: dict

    def __post_init__(self):
        aware_utc(self.timestamp)
        if any(not isinstance(v, str) or not v.strip() for v in (self.experiment_id, self.network_version)):
            raise ContractError("experiment ID and network version are required")
        if not isinstance(self.source_sha256, str) or len(self.source_sha256) != 64 or any(c not in "0123456789abcdef" for c in self.source_sha256):
            raise ContractError("source_sha256 must be a lowercase SHA-256 digest")
        if not isinstance(self.role, str) or self.role not in {"development", "held_out"} or not isinstance(self.sampling, dict):
            raise ContractError("plan needs an explicit development/held_out role and sampling description")
        if not self.cases or any(not isinstance(c, ODCase) for c in self.cases) or len({c.case_id for c in self.cases}) != len(self.cases):
            raise ContractError("plan cases must be nonempty with unique case_id values")

    def to_dict(self):
        data = asdict(self)
        data["timestamp"] = self.timestamp.isoformat()
        return data


def load_plan(path: Path) -> ExperimentPlan:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=_object, parse_constant=_constant)
        fields = {"experiment_id", "network_version", "source_sha256", "timestamp", "role", "cases", "sampling"}
        if not isinstance(data, dict) or set(data) != fields or not isinstance(data["cases"], list):
            raise ContractError("experiment plan requires exactly the documented fields")
        cases = tuple(ODCase(**row) for row in data["cases"])
        return ExperimentPlan(**{**data, "timestamp": datetime.fromisoformat(data["timestamp"]), "cases": cases})
    except (OSError, ValueError, TypeError, KeyError) as error:
        if isinstance(error, ContractError): raise
        raise ContractError(f"invalid experiment plan: {error}") from error


def sample_plan(graph, *, timestamp: datetime, count: int = 20, seed: int = 2601) -> ExperimentPlan:
    nodes = sorted(graph.nodes)
    if type(count) is not int or count < 1 or count > len(nodes) * (len(nodes) - 1) or type(seed) is not int:
        raise ContractError("sample count must fit distinct directed node pairs; seed must be integer")
    # Index sampling avoids rejection loops even when all directed pairs are requested.
    indexes = random.Random(seed).sample(range(len(nodes) * (len(nodes) - 1)), count)
    pairs = []
    for i, index in enumerate(indexes):
        a, b = divmod(index, len(nodes) - 1)
        b += b >= a
        pairs.append(ODCase(f"sample-{i + 1:04d}", nodes[a], nodes[b]))
    return ExperimentPlan(f"uniform-nodes-seed-{seed}", graph.network.version, graph.network.source_sha256,
                          timestamp, "development", tuple(pairs),
                          dict(method="uniform distinct directed pairs from sorted persistent node IDs", seed=seed, count=count,
                               reachability_filter=False, field_verified=False))


def _stats(values):
    if not values: return dict(n=0, min=None, median=None, p95=None, max=None, mean=None)
    values = sorted(values)
    return dict(n=len(values), min=values[0], median=median(values), p95=values[math.ceil(.95 * len(values)) - 1], max=values[-1], mean=mean(values))


def _invariants(result, alpha):
    if result.status != "ok": return []
    baseline, candidate, metrics = result.baseline, result.candidate, result.metrics
    errors = []
    if candidate.distance_m + 1e-7 < baseline.distance_m:
        errors.append("candidate shorter than distance-optimal baseline")
    if alpha == 0 and not math.isclose(candidate.cost_m, baseline.cost_m, rel_tol=1e-10, abs_tol=1e-7):
        errors.append("alpha zero does not recover baseline cost")
    if metrics.evidence in {"computed", "mock", "empty"} and not candidate.fallback_edge_ids:
        baseline_objective = baseline.distance_m + alpha * baseline.sunlit_distance_m
        if candidate.cost_m > baseline_objective + max(1e-7, baseline_objective * 1e-10):
            errors.append("candidate objective exceeds feasible baseline objective")
    return errors


def run_experiment(service: RoutingService, plan: ExperimentPlan, *, alphas=(0, 1, 2, 5), repeats=3,
                   mode="development", unknown_policy="exclude") -> dict:
    if plan.network_version != service.graph.network.version or plan.source_sha256 != service.graph.network.source_sha256:
        raise ContractError("experiment plan targets a different network/source snapshot")
    alphas = tuple(alphas)
    if not alphas or any(isinstance(a, bool) or not isinstance(a, (float, int)) or not math.isfinite(a) or a < 0 for a in alphas) or len(set(alphas)) != len(alphas):
        raise ContractError("alpha values must be unique finite nonnegative numbers")
    if type(repeats) is not int or not 1 <= repeats <= 100:
        raise ContractError("repeats must be an integer in 1–100")
    RoutingRequest(plan.network_version, plan.cases[0].origin, plan.cases[0].destination, plan.timestamp,
                   mode=mode, unknown_policy=unknown_policy)
    if mode == "evaluation":
        from .exposure_io import ExposureSnapshot
        if not isinstance(service.exposure, ExposureSnapshot):
            raise ContractError("formal experiments require a validated immutable exposure snapshot")
        service.exposure.require_evaluation_ready()
    started = perf_counter()
    rows = []
    # Rotate alpha order by repeat to avoid always timing one alpha first.
    for repeat in range(repeats):
        order = alphas[repeat % len(alphas):] + alphas[:repeat % len(alphas)]
        for case in plan.cases:
            for alpha in order:
                request = RoutingRequest(plan.network_version, case.origin, case.destination, plan.timestamp,
                                         alpha=alpha, mode=mode, unknown_policy=unknown_policy)
                wall = perf_counter()
                result = service.compare(request)
                elapsed = (perf_counter() - wall) * 1000
                errors = _invariants(result, alpha)
                metrics = result.metrics.to_dict() if result.metrics else None
                if result.status != "ok": outcome = "query_failed"
                elif metrics["evidence"] == "incomplete": outcome = "exposure_incomplete"
                elif metrics["sunlit_reduction_m"] > 1e-7: outcome = "sunlit_improved"
                elif metrics["sunlit_reduction_m"] < -1e-7: outcome = "sunlit_worse"
                else: outcome = "no_sunlit_change"
                routes = {}
                for name, route in (("baseline", result.baseline), ("candidate", result.candidate)):
                    if route is None: routes[name] = None; continue
                    data = route.to_dict()
                    # Full source geometry remains in the network package; IDs are enough to reconstruct.
                    data.pop("geometry_3d")
                    routes[name] = data
                rows.append(dict(case_id=case.case_id, repeat=repeat, alpha=alpha, status=result.status,
                                 message=result.message, outcome=outcome, metrics=metrics, invariant_errors=errors,
                                 wall_ms=elapsed, timings_ms=result.timings_ms, **routes))
    summaries = []
    for alpha in alphas:
        selected = [row for row in rows if row["alpha"] == alpha]
        groups = {}
        for evidence in ("computed", "mock", "incomplete", "empty"):
            metrics = [row["metrics"] for row in selected if row["metrics"] and row["metrics"]["evidence"] == evidence]
            groups[evidence] = dict(queries=len(metrics), sunlit_reduction_m=_stats([m["sunlit_reduction_m"] for m in metrics if m["sunlit_reduction_m"] is not None]))
        phases = {}
        for name in ("baseline", "candidate"):
            routes = [row[name] for row in selected if row[name] is not None]
            keys = sorted({key for route in routes for key in route["timings_ms"]})
            phases[name] = {key: _stats([route["timings_ms"][key] for route in routes if key in route["timings_ms"]]) for key in keys}
        summaries.append(dict(alpha=alpha, queries=len(selected), statuses=dict(Counter(r["status"] for r in selected)),
                              outcomes=dict(Counter(r["outcome"] for r in selected)), metric_groups=groups,
                              eligible_queries=sum(bool(r["metrics"] and r["metrics"]["evaluation_eligible"]) for r in selected),
                              wall_ms=_stats([r["wall_ms"] for r in selected]), phase_ms=phases,
                              wall_by_status_ms={status: _stats([r["wall_ms"] for r in selected if r["status"] == status]) for status in sorted({r["status"] for r in selected})}))
    return dict(plan=plan.to_dict(), rows=rows, summary=dict(queries=len(rows), cases=len(plan.cases),
                unique_od=len({(case.origin, case.destination) for case in plan.cases}), repeats=repeats,
                alphas=alphas, mode=mode, unknown_policy=unknown_policy, algorithm="Dijkstra", by_alpha=summaries,
                invariant_errors=sum(len(r["invariant_errors"]) for r in rows), checks_passed=all(not r["invariant_errors"] for r in rows),
                experiment_wall_ms=(perf_counter() - started) * 1000,
                b_precomputation_ms=None, raw_gis_preparation_ms=None, field_validation_complete=False))


def write_experiment(report: dict, destination: Path, *, setup: dict, provenance: dict):
    destination = Path(destination).resolve()
    if any(p.name.lower().endswith(".gdb") for p in (destination, *destination.parents)):
        raise ContractError("experiment output cannot be inside a FileGDB")
    if destination.exists(): raise ContractError("experiment output already exists; choose a new directory")
    destination.mkdir(parents=True, exist_ok=False)
    contents = {"plan.json": json.dumps(report["plan"], ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n",
                "runs.jsonl": "".join(json.dumps(row, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n" for row in report["rows"]),
                "summary.json": json.dumps(report["summary"], ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"}
    hashes = {}
    for name, content in contents.items():
        data = content.encode("utf-8")
        with (destination / name).open("xb") as stream: stream.write(data)
        hashes[name] = hashlib.sha256(data).hexdigest()
    manifest = dict(schema_version="1.0", generated_at=datetime.now(timezone.utc).isoformat(), setup=setup, provenance=provenance,
                    environment=dict(python=platform.python_version(), platform=platform.platform(), machine=platform.machine(),
                                     processor=platform.processor(), logical_cpu_count=os.cpu_count()),
                    file_sha256=hashes, limitations=["timings vary by hardware and cache state", "source and field validation remain separate",
                    "provider timing is nested inside search/metrics; do not add it again", "B precomputation and raw GIS preparation were not measured"])
    with (destination / "manifest.json").open("x", encoding="utf-8") as stream:
        json.dump(manifest, stream, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")
    return manifest
