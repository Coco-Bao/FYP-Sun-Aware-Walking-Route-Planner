"""Shortest-path behavior, independent reference costs and service failures."""
from contextlib import redirect_stdout
from dataclasses import replace
from datetime import datetime
import io
import json
import math
from pathlib import Path
import random
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from sunroute.cli import main
from sunroute.contracts import ContractError, CostResult, ExposureRecord, RouteQuery
from sunroute.costs import ExposureWeightedCost
from sunroute.network.graph import DirectedMultiGraph
from sunroute.network.identifiers import node_id
from sunroute.network.io import write_package
from sunroute.network.normalize import SourceFeature, normalize
from sunroute.network.readers import SourceData
from sunroute.routing.service import RoutingRequest, RoutingService
from sunroute.routing.search import dijkstra

STAMP = datetime.fromisoformat("2026-10-13T12:00:00+08:00")
A, B, C, D = (0., 0., 0.), (3., 0., 0.), (3., 4., 0.), (20., 0., 0.)


def source(rid, points, **attrs):
    return SourceFeature(rid, (tuple(points),), {"PedestrianRouteID": rid, "Enabled": 1, "Direction": 0,
                         "WeatherProof": 2, "Location": 1, **attrs}, rid)


def graph(features, tables=None):
    network = normalize(features, settings={}, source_sha256="a" * 64)
    network.related_tables = tables or {}
    return DirectedMultiGraph(network, network.related_tables)


def request(g, origin=A, destination=C, **options):
    return RoutingRequest(g.network.version, node_id(origin), node_id(destination), STAMP, **options)


class Exposure:
    def __init__(self, status="mock", versions=False):
        self.status, self.versions = status, versions

    def get_exposure(self, *, network_version, segment_id, timestamp):
        segment = self.segments[segment_id]
        return ExposureRecord(network_version, str(segment.source_route_id) if self.versions else "test-v1",
                              segment_id, timestamp, self.status, 0 if segment.source_route_id == 3 else 1)


def covered_service(graph, **options):
    exposure = Exposure(status="computed")
    exposure.segments = {s.segment_id: s for s in graph.network.segments}
    return RoutingService(graph, exposure_provider=exposure, **options)


class RoutingTests(unittest.TestCase):
    def setUp(self):
        # Direct edge has longer bent geometry; the two-edge alternative is 7 m.
        self.g = graph([source(1, [A, B]), source(2, [B, C]), source(3, [A, (0., 8., 0.), C])])

    def test_default_shortest_uses_distance_not_edge_count(self):
        result = covered_service(self.g).route(request(self.g))
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.distance_m, 7)
        self.assertEqual(result.cost_m, 7)
        self.assertEqual(len(result.edge_ids), 2)
        self.assertEqual(result.geometry_3d, (A, B, C))
        self.assertEqual(result.cost_sources, ("distance_only",) * 2)
        self.assertEqual(result.sunlit_distance_m, 7)

    def test_shortest_does_not_call_injected_provider(self):
        class Bomb:
            def get_cost(self, *_):
                raise AssertionError("B must not be called")
        self.assertEqual(covered_service(self.g, cost_provider=Bomb()).route(request(self.g, mode="evaluation")).cost_m, 7)

    def test_no_exposure_has_no_path(self):
        result = RoutingService(self.g).route(request(self.g, objective="sun_aware", alpha=3))
        self.assertEqual(result.status, "no_path")
        self.assertFalse(result.edge_ids)

    def test_weighted_provider_can_change_route(self):
        exposure = Exposure()
        exposure.segments = {s.segment_id: s for s in self.g.network.segments}
        service = RoutingService(self.g, exposure_provider=exposure, cost_provider=ExposureWeightedCost(exposure))
        result = service.route(request(self.g, objective="sun_aware", alpha=2))
        self.assertEqual(result.status, "ok")
        self.assertEqual(len(result.edge_ids), 1)
        self.assertEqual(result.mock_edge_ids, result.edge_ids)
        self.assertEqual(result.exposure_version, "test-v1")
        self.assertAlmostEqual(result.cost_m, 13)
        self.assertEqual(service.route(request(self.g, objective="sun_aware", alpha=0)).cost_m, 7)

    def test_reverse_geometry_and_one_way(self):
        g = graph([source(1, [A, B, C], Direction=1)])
        self.assertEqual(covered_service(g).route(request(g, C, A)).status, "no_path")
        g = graph([source(1, [A, B, C], Direction=-1)])
        result = covered_service(g).route(request(g, C, A))
        self.assertEqual(result.geometry_3d, (C, B, A))
        self.assertEqual(result.distance_m, 7)
        self.assertEqual(covered_service(g).route(request(g)).status, "no_path")

    def test_same_node_has_zero_cost_and_one_point(self):
        result = covered_service(self.g).route(request(self.g, A, A, mode="evaluation"))
        self.assertEqual((result.status, result.cost_m, result.distance_m), ("ok", 0, 0))
        self.assertEqual(result.node_ids, (node_id(A),))
        self.assertEqual(result.geometry_3d, (A,))
        self.assertFalse(result.edge_ids)

    def test_disconnected_and_wrong_height_are_not_snapped(self):
        g = graph([source(1, [A, B]), source(2, [(3., 0., 5.), C])])
        self.assertEqual(covered_service(g).route(request(g)).status, "no_path")
        result = covered_service(g).route(request(g, (0., 0., 5.), C))
        self.assertEqual(result.status, "endpoint_unmatched")
        self.assertIsNone(result.distance_m)

    def test_parallel_edge_access_is_preserved(self):
        tables = {"AccessTime": [{"AccessTimeID": 1, "AccessTimeType": "CLOSE"}],
                  "AccessTimeDetails": [{"AccessTimeID": 1, "DayCode": "ED", "FromTime": 0, "ToTime": 2359}]}
        g = graph([source(1, [A, C], AccessTimeID=1), source(2, [A, B, C])], tables)
        result = covered_service(g).route(request(g))
        self.assertEqual(result.status, "ok")
        self.assertEqual(g.edges[result.edge_ids[0]].segment.source_route_id, 2)
        self.assertEqual(result.distance_m, 7)

    def test_unknown_policy_exclude_allow_error(self):
        g = graph([source(1, [A, C], AccessTimeID=99)])
        service = covered_service(g)
        self.assertEqual(service.route(request(g)).status, "no_path")
        allowed = service.route(request(g, unknown_policy="allow"))
        self.assertEqual(allowed.unknown_access_edge_ids, allowed.edge_ids)
        self.assertIn("unknown_access_allowed", allowed.warnings)
        self.assertEqual(service.route(request(g, unknown_policy="error")).status, "invalid_input")

    def test_missing_cost_in_evaluation_fails(self):
        result = RoutingService(self.g).route(request(self.g, objective="sun_aware", mode="evaluation"))
        self.assertEqual(result.status, "no_path")
        self.assertFalse(result.edge_ids)

    def test_custom_mock_and_default_evaluation_fail_on_examined_edges(self):
        for source_name in ("mock_exposure", "default_length"):
            class Provider:
                def get_cost(self, edge, query):
                    return CostResult(edge.edge_id, edge.segment.length_m, source_name,
                                      query.alpha if source_name == "mock_exposure" else 0,
                                      0 if source_name == "mock_exposure" else None,
                                      "v1" if source_name == "mock_exposure" else None)
            result = covered_service(self.g, cost_provider=Provider()).route(request(self.g, objective="sun_aware", mode="evaluation"))
            self.assertEqual(result.status, "exposure_unavailable")

    def test_bad_cost_identity_lower_bound_formula_source_rejected(self):
        for invalid in ("id", "lower_bound", "formula", "source", "fraction", "length_metadata", "distance_only_positive_alpha"):
            class Provider:
                def get_cost(self, edge, query):
                    if invalid == "id":
                        return CostResult("wrong", edge.segment.length_m, "default_length", 0, None, None)
                    if invalid == "lower_bound":
                        return CostResult(edge.edge_id, 0, "default_length", 0, None, None)
                    if invalid == "distance_only_positive_alpha":
                        return CostResult(edge.edge_id, edge.segment.length_m, "distance_only", 0, None, None)
                    if invalid == "formula":
                        return CostResult(edge.edge_id, edge.segment.length_m, "weighted_exposure", query.alpha, 1, "v1")
                    if invalid == "fraction":
                        return CostResult(edge.edge_id, edge.segment.length_m, "weighted_exposure", query.alpha, float("nan"), "v1")
                    return CostResult(edge.edge_id, edge.segment.length_m,
                                      "bad" if invalid == "source" else "default_length", 0, 0, None)
            with self.subTest(invalid=invalid):
                result = covered_service(self.g, cost_provider=Provider()).route(request(self.g, objective="sun_aware"))
                self.assertEqual(result.status, "invalid_input")

    def test_mixed_exposure_versions_rejected(self):
        exposure = Exposure(status="computed", versions=True)
        exposure.segments = {s.segment_id: s for s in self.g.network.segments}
        result = RoutingService(self.g, exposure_provider=exposure, cost_provider=ExposureWeightedCost(exposure)).route(request(self.g, objective="sun_aware"))
        self.assertEqual(result.status, "invalid_input")

    def test_query_validation_and_network_version(self):
        for changes in ({"alpha": True}, {"alpha": -1}, {"alpha": float("inf")}, {"timestamp": datetime(2026, 10, 13)},
                        {"origin": ""}, {"objective": "fastest"}, {"unknown_policy": "guess"}):
            with self.subTest(changes=changes), self.assertRaises(ContractError):
                replace(request(self.g), **changes)
        result = covered_service(self.g).route(replace(request(self.g), network_version="wrong"))
        self.assertEqual(result.status, "invalid_input")

    def test_search_rejects_different_snapshot_time(self):
        query = RouteQuery(self.g.network.version, datetime.fromisoformat("2026-10-13T13:00:00+08:00"), 0)
        with self.assertRaises(ContractError):
            dijkstra(self.g.snapshot(STAMP), node_id(A), node_id(C), ExposureWeightedCost(), query)

    def test_vertical_distance_is_not_zero(self):
        g = graph([source(1, [A, (0., 0., 12.)])])
        self.assertEqual(covered_service(g).route(request(g, A, (0., 0., 12.))).cost_m, 12)

    def test_stale_heap_entries_and_cycles(self):
        g = graph([source(1, [A, (0., 8., 0.), B]), source(2, [A, C]), source(3, [C, B]), source(4, [B, D])])
        result = covered_service(g).route(request(g, A, D))
        self.assertAlmostEqual(result.cost_m, 26)
        self.assertEqual(result.geometry_3d, (A, C, B, D))

    def test_ties_are_reproducible(self):
        features = [source(1, [A, B, C]), source(2, [A, B]), source(3, [B, C])]
        first = graph(features)
        second = graph(list(reversed(features)))
        r1 = covered_service(first).route(request(first))
        r2 = covered_service(second).route(request(second))
        self.assertEqual(r1.cost_m, 7)
        self.assertEqual(r1.edge_ids, r2.edge_ids)

    def test_reference_bellman_ford_random_directed_graphs(self):
        rng = random.Random(8301)
        points = [(float(i), float(i * i % 7), float(i % 3)) for i in range(8)]
        for trial in range(12):
            arcs, features = [], []
            for i in range(8):
                for j in range(8):
                    if i != j and rng.random() < .22:
                        arcs.append((i, j, math.dist(points[i], points[j])))
                        features.append(source(len(features) + 1, [points[i], points[j]], Direction=1))
            g = graph(features)
            service = covered_service(g)
            for start in range(8):
                distances = [math.inf] * 8
                distances[start] = 0
                for _ in range(7):
                    for a, b, length in arcs:
                        distances[b] = min(distances[b], distances[a] + length)
                for end in range(8):
                    if node_id(points[start]) not in g.nodes or node_id(points[end]) not in g.nodes:
                        continue
                    result = service.route(request(g, points[start], points[end]))
                    with self.subTest(trial=trial, start=start, end=end):
                        if math.isinf(distances[end]):
                            self.assertEqual(result.status, "no_path")
                        else:
                            self.assertEqual(result.status, "ok")
                            self.assertAlmostEqual(result.cost_m, distances[end], places=10)

    def test_cli_success_failure_and_input_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "network"
            data = SourceData([], {}, "a" * 64, {}, [])
            write_package(self.g.network, data, target)
            args = ["--network", str(target), "--origin", node_id(A), "--destination", node_id(C), "--timestamp", STAMP.isoformat()]
            for extra, code, status in (([], 1, "no_path"), (["--destination", "missing"], 1, "endpoint_unmatched"),
                                        (["--timestamp", "2026-10-13T12:00:00"], 2, "invalid_input")):
                stream = io.StringIO()
                with redirect_stdout(stream):
                    self.assertEqual(main(args + extra), code)
                result = json.loads(stream.getvalue())
                self.assertEqual(result["status"], status)
                if status == "ok":
                    self.assertEqual(result["vertical_crs"], "EPSG:5738")
                    self.assertEqual(result["distance_m"], 7)


if __name__ == "__main__":
    unittest.main()
