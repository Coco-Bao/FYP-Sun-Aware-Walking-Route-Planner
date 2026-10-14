"""Snapshot interoperability, incomplete metrics and paired-search behavior."""
from contextlib import redirect_stdout
from dataclasses import replace
from datetime import datetime
import io
import json
import math
import random
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from sunroute.cli import main
from sunroute.contracts import ContractError, ExposureRecord, ExposureUnavailable
from sunroute.costs import ExposureWeightedCost
from sunroute.exposure_io import ExposureSnapshot, load_snapshot
from sunroute.network.graph import DirectedMultiGraph
from sunroute.network.identifiers import node_id
from sunroute.network.io import write_package
from sunroute.network.normalize import SourceFeature, normalize
from sunroute.network.readers import SourceData
from sunroute.routing.service import RoutingRequest, RoutingService
from sunroute.routing.metrics import compare_metrics

STAMP = datetime.fromisoformat("2026-10-13T12:00:00+08:00")
A, B, C = (0., 0., 0.), (3., 0., 0.), (3., 4., 0.)


def fixture():
    features = [SourceFeature(rid, (tuple(points),), {"PedestrianRouteID": rid, "Enabled": 1, "Direction": 0,
                                                   "WeatherProof": 2, "Location": 1}, rid)
                for rid, points in [(1, [A, B]), (2, [B, C]), (3, [A, (0., 8., 0.), (3., 8., 0.), C])]]
    net = normalize(features, settings={}, source_sha256="a" * 64)
    return DirectedMultiGraph(net, {})


def envelope(g, status="mock"):
    return dict(interface_version="1.0", network_version=g.network.version, exposure_version="artificial-v1",
                timestamp=STAMP.isoformat(), records=[dict(segment_id=s.segment_id, status=status,
                    sun_fraction=0 if s.source_route_id == 3 else 1) for s in g.network.segments])


class ExposureMetricsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "exposure.json"
        self.g = fixture()
        self.data = envelope(self.g)
        self.req = RoutingRequest(self.g.network.version, node_id(A), node_id(C), STAMP, alpha=2)

    def load(self, data=None, **options):
        self.path.write_text(json.dumps(self.data if data is None else data), encoding="utf-8")
        return load_snapshot(self.path, network_version=self.g.network.version,
                             segment_ids=[s.segment_id for s in self.g.network.segments], timestamp=STAMP, **options)

    def test_direct_wrapped_and_utc_equivalent_snapshot(self):
        for data in (self.data, {"exposure": self.data, "note": "test"}):
            snapshot = self.load(data)
            record = snapshot.get_exposure(network_version=self.g.network.version,
                    segment_id=self.data["records"][0]["segment_id"], timestamp=STAMP.astimezone(datetime.fromisoformat("2026-10-13T04:00:00+00:00").tzinfo))
            self.assertEqual(record.sun_fraction, 1)
            self.assertEqual(snapshot.coverage()["omitted_segments"], 0)
        self.data["timestamp"] = "2026-10-13T04:00:00+00:00"
        self.load()

    def test_unknown_duplicate_and_wrong_identity_rejected(self):
        for fault in ("unknown", "duplicate", "version", "interface", "time", "naive", "extra", "record_extra"):
            data = json.loads(json.dumps(self.data))
            if fault == "unknown": data["records"][0]["segment_id"] = "unknown"
            if fault == "duplicate": data["records"].append(data["records"][0])
            if fault == "version": data["network_version"] = "old"
            if fault == "interface": data["interface_version"] = "2"
            if fault == "time": data["timestamp"] = "2026-10-13T13:00:00+08:00"
            if fault == "naive": data["timestamp"] = "2026-10-13T12:00:00"
            if fault == "extra": data["network_verison"] = "typo"
            if fault == "record_extra": data["records"][0]["network_version"] = "old"
            with self.subTest(fault=fault), self.assertRaises(ContractError): self.load(data)

    def test_illegal_fractions_and_statuses_rejected(self):
        for status, value in (("mock", True), ("computed", -1), ("computed", 2), ("computed", None),
                              ("computed", float("nan")), ("computed", float("inf")), ("missing", 0),
                              ("failed", 1), ("confirmed_covered", .1), ("unknown", 0), ("mock", "0")):
            data = json.loads(json.dumps(self.data))
            data["records"][0].update(status=status, sun_fraction=value)
            with self.subTest(status=status, value=value), self.assertRaises(ContractError): self.load(data)

    def test_duplicate_json_keys_invalid_json_and_record_shape(self):
        for raw in ('{"network_version":"a","network_version":"b"}', '[]', '{',
                    json.dumps({**self.data, "records": {}}), json.dumps({**self.data, "exposure_version": 2})):
            self.path.write_text(raw, encoding="utf-8")
            with self.subTest(raw=raw), self.assertRaises(ContractError):
                load_snapshot(self.path, network_version=self.g.network.version, segment_ids=[], timestamp=STAMP)

    def test_snapshot_is_immutable_and_lookup_checks_identity(self):
        snap = self.load()
        with self.assertRaises(TypeError): snap.records["new"] = None
        for changes in ({"network_version": "old"}, {"segment_id": "unknown"}, {"timestamp": datetime.fromisoformat("2026-10-13T13:00:00+08:00")}):
            args = dict(network_version=self.g.network.version, segment_id=self.data["records"][0]["segment_id"], timestamp=STAMP)
            args.update(changes)
            with self.assertRaises(ContractError): snap.get_exposure(**args)

    def test_evaluation_rejects_mock_omitted_missing_and_failed(self):
        with self.assertRaises(ContractError): self.load(mode="evaluation")
        for fault in ("omit", "missing", "failed"):
            data = envelope(self.g, "computed")
            if fault == "omit": data["records"].pop()
            else: data["records"][0].update(status=fault, sun_fraction=None)
            with self.subTest(fault=fault), self.assertRaises(ExposureUnavailable): self.load(data, mode="evaluation")
        self.load(envelope(self.g, "computed"), mode="evaluation")

    def test_mock_search_switch_and_comparison_metrics(self):
        service = RoutingService(self.g, exposure_provider=self.load())
        result = service.compare(self.req)
        self.assertEqual(result.status, "ok")
        self.assertEqual((result.baseline.distance_m, result.candidate.distance_m), (7, 15))
        self.assertEqual((result.baseline.sunlit_distance_m, result.candidate.sunlit_distance_m), (7, 0))
        self.assertEqual(result.candidate.cost_m, 15)
        self.assertEqual(result.metrics.sunlit_reduction_m, 7)
        self.assertEqual(result.metrics.sunlit_reduction_ratio, 1)
        self.assertEqual(result.metrics.detour_distance_m, 8)
        self.assertAlmostEqual(result.metrics.detour_ratio, 8 / 7)
        self.assertEqual(result.metrics.weighted_cost_change_m, -6)
        self.assertEqual(result.metrics.evidence, "mock")
        self.assertFalse(result.metrics.evaluation_eligible)

    def test_alpha_zero_comparison_is_identical(self):
        result = RoutingService(self.g, exposure_provider=self.load()).compare(replace(self.req, alpha=0))
        self.assertEqual(result.baseline.edge_ids, result.candidate.edge_ids)
        self.assertEqual(result.metrics.sunlit_reduction_m, 0)
        self.assertEqual(result.metrics.detour_distance_m, 0)

    def test_missing_metrics_keep_partial_known_length_and_null_total(self):
        self.data["records"][1].update(status="failed", sun_fraction=None)
        service = RoutingService(self.g, exposure_provider=self.load())
        result = service.compare(self.req)
        self.assertEqual(result.status, "ok")
        self.assertIsNone(result.baseline.sunlit_distance_m)
        self.assertEqual(result.baseline.known_sunlit_distance_m, 3)
        self.assertEqual(result.baseline.exposure_known_distance_m, 3)
        self.assertEqual(result.baseline.exposure_status, "partial")
        self.assertIsNone(result.metrics.sunlit_reduction_m)
        self.assertIsNone(result.metrics.weighted_cost_change_m)
        self.assertEqual(result.metrics.evidence, "incomplete")

    def test_no_provider_comparison_never_claims_sunlit_zero(self):
        result = RoutingService(self.g).compare(self.req)
        self.assertEqual(result.status, "ok")
        self.assertIsNone(result.baseline.sunlit_distance_m)
        self.assertIsNone(result.candidate.sunlit_distance_m)
        self.assertEqual(result.metrics.evidence, "incomplete")
        self.assertFalse(result.metrics.evaluation_eligible)

    def test_zero_sun_and_zero_distance_denominators(self):
        for record in self.data["records"]: record.update(status="confirmed_covered", sun_fraction=0)
        service = RoutingService(self.g, exposure_provider=self.load())
        result = service.compare(self.req)
        self.assertEqual(result.metrics.sunlit_reduction_m, 0)
        self.assertIsNone(result.metrics.sunlit_reduction_ratio)
        empty = service.compare(replace(self.req, destination=self.req.origin))
        self.assertEqual(empty.baseline.sunlit_distance_m, 0)
        self.assertIsNone(empty.metrics.detour_ratio)
        self.assertIsNone(empty.metrics.sunlit_reduction_ratio)
        self.assertFalse(empty.metrics.evaluation_eligible)

    def test_computed_schema_can_pass_evaluation_without_claiming_real_validation(self):
        # Artificial values marked computed test the schema only, not B accuracy.
        snap = self.load(envelope(self.g, "computed"), mode="evaluation")
        result = RoutingService(self.g, exposure_provider=snap).compare(replace(self.req, mode="evaluation"))
        self.assertEqual(result.status, "ok")
        self.assertTrue(result.metrics.evaluation_eligible)
        self.assertIn("field_validation_pending", result.candidate.warnings)

    def test_reverse_direction_uses_same_physical_exposure(self):
        result = RoutingService(self.g, exposure_provider=self.load()).route(replace(self.req, origin=node_id(C), destination=node_id(A)))
        self.assertEqual(result.geometry_3d, (C, B, A))
        self.assertEqual(result.sunlit_distance_m, 7)

    def test_incompatible_comparisons_rejected(self):
        result = RoutingService(self.g, exposure_provider=self.load()).compare(self.req)
        for change in ({"network_version": "old"}, {"origin": "other"}, {"unknown_policy": "allow"}, {"exposure_version": "other"}):
            with self.subTest(change=change), self.assertRaises(ContractError):
                compare_metrics(result.baseline, replace(result.candidate, **change), 2)

    def test_one_read_per_segment_shared_between_searches_and_metrics(self):
        records = self.load().records
        calls = {}
        class Changing:
            def get_exposure(inner, *, network_version, segment_id, timestamp):
                calls[segment_id] = calls.get(segment_id, 0) + 1
                if calls[segment_id] > 1: raise AssertionError("snapshot was read twice")
                return records[segment_id]
        result = RoutingService(self.g, exposure_provider=Changing()).compare(self.req)
        self.assertEqual(result.status, "ok")
        self.assertEqual(set(calls.values()), {1})

    def test_cost_and_metric_fraction_mismatch_rejected(self):
        costs = self.load()
        data = envelope(self.g)
        for row in data["records"]: row["sun_fraction"] = 0
        metrics = self.load(data)
        service = RoutingService(self.g, cost_provider=ExposureWeightedCost(costs), exposure_provider=metrics)
        result = service.route(replace(self.req, objective="sun_aware", alpha=.1))
        self.assertEqual(result.status, "invalid_input")

    def test_omitted_sparse_records_are_unknown_and_strict_alpha_zero_requires_metrics(self):
        self.data["records"] = []
        snapshot = self.load()
        self.assertEqual(snapshot.coverage()["omitted_segments"], 3)
        result = RoutingService(self.g, exposure_provider=snapshot).compare(self.req)
        self.assertEqual(result.metrics.evidence, "incomplete")
        self.assertEqual(len(result.baseline.exposure_missing_edge_ids), 2)
        strict = RoutingService(self.g, exposure_provider=snapshot).compare(replace(self.req, mode="evaluation", alpha=0))
        self.assertEqual(strict.status, "exposure_unavailable")
        # Distance-only routing still works without B, including evaluation.
        self.assertEqual(RoutingService(self.g).route(replace(self.req, mode="evaluation")).status, "ok")

    def test_negative_reduction_and_overflow_are_not_hidden(self):
        result = RoutingService(self.g, exposure_provider=self.load()).compare(self.req)
        worse = replace(result.candidate, sunlit_distance_m=10)
        self.assertEqual(compare_metrics(result.baseline, worse, 2).sunlit_reduction_m, -3)
        with self.assertRaises(ContractError): compare_metrics(result.baseline, worse, float("inf"))
        with self.assertRaises(ContractError): compare_metrics(result.baseline, worse, 1e308)

    def test_exposure_provider_errors_are_not_silently_swallowed(self):
        class Broken:
            def get_exposure(self, **kwargs): raise RuntimeError("implementation failed")
        with self.assertRaises(RuntimeError): RoutingService(self.g, exposure_provider=Broken()).compare(self.req)

    def test_metric_identity_mismatch_fails_even_for_baseline(self):
        records = self.load().records
        class Wrong:
            def get_exposure(inner, *, network_version, segment_id, timestamp):
                return replace(records[segment_id], network_version="old")
        self.assertEqual(RoutingService(self.g, exposure_provider=Wrong()).route(self.req).status, "invalid_input")

    def test_weighted_random_graphs_match_independent_reference(self):
        rng = random.Random(4204)
        points = [(float(i), float(i * i % 5), float(i % 2)) for i in range(6)]
        for trial in range(8):
            features, arcs, fractions = [], [], {}
            for start in range(6):
                for end in range(6):
                    if start != end and rng.random() < .3:
                        rid = len(features) + 1
                        fraction = rng.random()
                        fractions[rid] = fraction
                        features.append(SourceFeature(rid, ((points[start], points[end]),),
                            {"PedestrianRouteID": rid, "Enabled": 1, "Direction": 1, "WeatherProof": 2, "Location": 1}, rid))
                        arcs.append((start, end, math.dist(points[start], points[end]) * (1 + 1.7 * fraction)))
            network = normalize(features, settings={}, source_sha256="b" * 64)
            g = DirectedMultiGraph(network, {})
            records = {s.segment_id: ExposureRecord(network.version, "random-mock-v1", s.segment_id, STAMP, "mock", fractions[s.source_route_id]) for s in network.segments}
            provider = ExposureSnapshot(network.version, "random-mock-v1", STAMP, records, frozenset(records))
            service = RoutingService(g, exposure_provider=provider)
            for start in range(6):
                costs = [math.inf] * 6
                costs[start] = 0
                for _ in range(5):
                    for a, b, cost in arcs: costs[b] = min(costs[b], costs[a] + cost)
                for end in range(6):
                    if node_id(points[start]) not in g.nodes or node_id(points[end]) not in g.nodes: continue
                    result = service.route(RoutingRequest(network.version, node_id(points[start]), node_id(points[end]), STAMP, objective="sun_aware", alpha=1.7))
                    with self.subTest(trial=trial, start=start, end=end):
                        if math.isinf(costs[end]): self.assertEqual(result.status, "no_path")
                        else:
                            self.assertEqual(result.status, "ok")
                            self.assertAlmostEqual(result.cost_m, costs[end], places=10)
                            self.assertAlmostEqual(result.cost_m, result.distance_m + 1.7 * result.sunlit_distance_m, places=10)

    def test_cli_exposure_comparison_and_strict_failures(self):
        target = Path(self.tmp.name) / "network"
        write_package(self.g.network, SourceData([], {}, "a" * 64, {}, []), target)
        self.load()
        args = ["--network", str(target), "--origin", self.req.origin, "--destination", self.req.destination,
                "--timestamp", STAMP.isoformat(), "--alpha", "2", "--compare", "--exposure", str(self.path)]
        stream = io.StringIO()
        with redirect_stdout(stream): self.assertEqual(main(args), 0)
        self.assertEqual(json.loads(stream.getvalue())["metrics"]["evidence"], "mock")
        stream = io.StringIO()
        with redirect_stdout(stream): self.assertEqual(main(args + ["--mode", "evaluation"]), 2)
        self.assertEqual(json.loads(stream.getvalue())["status"], "invalid_input")


if __name__ == "__main__":
    unittest.main()
