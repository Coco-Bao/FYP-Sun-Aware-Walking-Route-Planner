"""Run real graph search on source-bound cases; outputs stay local."""
import argparse
from datetime import datetime
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from sunroute.contracts import ContractError
from sunroute.network.graph import DirectedMultiGraph
from sunroute.network.io import load_package
from sunroute.routing.service import RoutingRequest, RoutingService
from check_network import source_endpoint


def reference_distance(snapshot, origin, destination):
    """Independent full-edge relaxation for small regression runs, not routing."""
    distances = {node: math.inf for node in snapshot.graph.nodes}
    distances[origin] = 0.0
    edges = [edge for edge in snapshot.graph.edges.values() if snapshot.edge_access(edge).allowed]
    for _ in range(len(distances) - 1):
        changed = False
        for edge in edges:
            candidate = distances[edge.from_node] + edge.segment.length_m
            if candidate < distances[edge.to_node]:
                distances[edge.to_node] = candidate
                changed = True
        if not changed:
            break
    return distances[destination]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--network", type=Path, required=True)
    parser.add_argument("--cases", type=Path, default=ROOT / "examples/topology-regression-cases.json")
    parser.add_argument("--verify-reference", action="store_true", help="compare with independent Bellman-Ford distance")
    args = parser.parse_args(argv)
    try:
        network = load_package(args.network)
        cases = json.loads(args.cases.read_text(encoding="utf-8"))
        if cases["source_sha256"] != network.source_sha256:
            raise ContractError("cases target a different source snapshot")
        service = RoutingService(DirectedMultiGraph(network, network.related_tables))
        outputs = []
        for case in cases["cases"]:
            request = RoutingRequest(network.version, source_endpoint(network, case["origin"]),
                                     source_endpoint(network, case["destination"]), datetime.fromisoformat(cases["timestamp"]))
            result = service.route(request)
            row = {"case_id": case["case_id"], "passed": result.status == ("ok" if case["expected_reachable"] else "no_path"),
                   "result": result.to_dict()}
            if args.verify_reference:
                expected = reference_distance(service.graph.snapshot(request.timestamp), request.origin, request.destination)
                agrees = result.status == "no_path" if math.isinf(expected) else result.status == "ok" and math.isclose(result.cost_m, expected, rel_tol=1e-12, abs_tol=1e-8)
                row.update(reference_distance_m=None if math.isinf(expected) else expected, reference_passed=agrees)
                row["passed"] &= agrees
            outputs.append(row)
        passed = bool(outputs) and all(row["passed"] for row in outputs)
        print(json.dumps({"passed": passed, "cases": outputs}, ensure_ascii=False, allow_nan=False))
        return 0 if passed else 1
    except (ContractError, OSError, ValueError, KeyError, TypeError) as error:
        print(f"Route demo failed: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
