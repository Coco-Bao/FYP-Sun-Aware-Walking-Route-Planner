"""Paired Dijkstra with explicitly artificial exposure; never a real shade result."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from sunroute.contracts import ContractError, Edge, Segment
from sunroute.exposure_io import load_snapshot
from sunroute.network.graph import DirectedMultiGraph
from sunroute.network.io import load_package
from sunroute.network.normalize import PreparedNetwork
from sunroute.routing.service import RoutingRequest, RoutingService
from check_network import source_endpoint


def artificial_graph(data):
    network = data["network"]
    version = network["network_version"]
    segments = {row["segment_id"]: Segment(network_version=version, **{**row, "geometry_3d": tuple(tuple(p) for p in row["geometry_3d"])})
                for row in network["segments"]}
    nodes, edges = {}, []
    for row in network["edges"]:
        edge = Edge(segment=segments[row["segment_id"]], **{k: v for k, v in row.items() if k != "segment_id"})
        points = tuple(reversed(edge.segment.geometry_3d)) if edge.reversed else edge.segment.geometry_3d
        for node, point in ((edge.from_node, points[0]), (edge.to_node, points[-1])):
            if node in nodes and nodes[node] != point:
                raise ContractError("artificial fixture has conflicting node coordinates")
            nodes[node] = point
        edges.append(edge)
    attributes = {str(s.source_route_id): {"PedestrianRouteID": s.source_route_id, "Enabled": 1, "Direction": 1} for s in segments.values()}
    provenance = {s.segment_id: {"operation": "preserve_source_part", "source_route_id": s.source_route_id} for s in segments.values()}
    prepared = PreparedNetwork(version, list(segments.values()), edges, nodes, attributes, provenance, [], {}, "artificial")
    return DirectedMultiGraph(prepared, {})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--network", type=Path, help="optional real geometry package; exposure remains mock")
    parser.add_argument("--cases", type=Path, default=ROOT / "examples/topology-regression-cases.json")
    args = parser.parse_args(argv)
    try:
        if args.network:
            network = load_package(args.network)
            graph = DirectedMultiGraph(network, network.related_tables)
            cases = json.loads(args.cases.read_text(encoding="utf-8"))
            if cases["source_sha256"] != network.source_sha256:
                raise ContractError("cases target a different source snapshot")
            stamp = datetime.fromisoformat(cases["timestamp"])
            exposure = dict(interface_version="1.0", network_version=network.version, exposure_version="artificial-source-id-pattern-v1",
                            timestamp=stamp.isoformat(), records=[dict(segment_id=s.segment_id, status="mock", sun_fraction=(s.source_route_id % 5) / 4)
                                                                for s in network.segments])
            queries = [(case["case_id"], source_endpoint(network, case["origin"]), source_endpoint(network, case["destination"]), case["expected_reachable"]) for case in cases["cases"]]
        else:
            data = json.loads((ROOT / "examples/ab-interface-v1.json").read_text(encoding="utf-8"))
            graph = artificial_graph(data)
            exposure = data["exposure"]
            stamp = datetime.fromisoformat(exposure["timestamp"])
            queries = [("artificial-7m-versus-15m", "n1", "n3", True)]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mock-exposure.json"
            path.write_text(json.dumps(exposure), encoding="utf-8")
            snapshot = load_snapshot(path, network_version=graph.network.version, segment_ids=[s.segment_id for s in graph.network.segments], timestamp=stamp)
            service = RoutingService(graph, exposure_provider=snapshot)
            rows = []
            for name, origin, destination, reachable in queries:
                result = service.compare(RoutingRequest(graph.network.version, origin, destination, stamp, alpha=2))
                passed = result.status == ("ok" if reachable else "no_path")
                if not args.network:
                    passed &= result.baseline.distance_m == 7 and result.candidate.distance_m == 15 and result.metrics.sunlit_reduction_m == 7
                rows.append(dict(case_id=name, passed=passed, result=result.to_dict()))
            passed = bool(rows) and all(row["passed"] for row in rows)
            print(json.dumps(dict(passed=passed, artificial_exposure=True, coverage=snapshot.coverage(), cases=rows), ensure_ascii=False, allow_nan=False))
            return 0 if passed else 1
    except (ContractError, OSError, ValueError, KeyError, TypeError) as error:
        print(f"Artificial exposure demo failed: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
