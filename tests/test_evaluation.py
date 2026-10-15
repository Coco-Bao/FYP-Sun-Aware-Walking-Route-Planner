"""Experiment accounting, independent OD sampling and persisted provenance."""
from contextlib import redirect_stdout
from dataclasses import replace
import hashlib
import io
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from sunroute.cli import main
from sunroute.contracts import ContractError, ExposureRecord
from sunroute.evaluation import ExperimentPlan, ODCase, load_plan, run_experiment, sample_plan, write_experiment
from sunroute.exposure_io import ExposureSnapshot
from sunroute.network.graph import DirectedMultiGraph
from sunroute.network.identifiers import node_id
from sunroute.network.io import write_package
from sunroute.network.readers import SourceData
from sunroute.routing.service import RoutingRequest, RoutingService
from test_exposure_metrics import fixture, envelope, A, C, STAMP


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        self.g = fixture()
        self.plan = ExperimentPlan("test-exp", self.g.network.version, "a" * 64, STAMP, "development",
            (ODCase("normal", node_id(A), node_id(C)), ODCase("unknown", node_id(A), "missing"),
             ODCase("empty", node_id(A), node_id(A))), {"method": "artificial test"})
        data = envelope(self.g)
        records = {r["segment_id"]: ExposureRecord(self.g.network.version, "mock-v1", r["segment_id"], STAMP, r["status"], r["sun_fraction"]) for r in data["records"]}
        self.snapshot = ExposureSnapshot(self.g.network.version, "mock-v1", STAMP, records, frozenset(records))
        self.service = RoutingService(self.g, exposure_provider=self.snapshot)

    def test_sample_is_stable_unique_and_bound_to_source(self):
        first = sample_plan(self.g, timestamp=STAMP, count=6, seed=1)
        second = sample_plan(self.g, timestamp=STAMP, count=6, seed=1)
        self.assertEqual(first.to_dict(), second.to_dict())
        self.assertEqual(len({(c.origin,c.destination) for c in first.cases}), 6)
        self.assertTrue(all(c.origin != c.destination for c in first.cases))
        self.assertFalse(first.sampling["reachability_filter"])
        self.assertEqual(first.role, "development")
        self.assertEqual(first.source_sha256, self.g.network.source_sha256)

    def test_invalid_samples_and_parameters_rejected(self):
        for count in (0, 7, True):
            with self.assertRaises(ContractError): sample_plan(self.g, timestamp=STAMP, count=count)
        for options in ({"alphas": []}, {"alphas": [1,1]}, {"alphas": [True]}, {"alphas": [float("nan")]},
                        {"alphas": [-1]}, {"repeats": 0}, {"repeats": True}, {"repeats": 101}):
            with self.subTest(options=options), self.assertRaises(ContractError): run_experiment(self.service, self.plan, **options)

    def test_every_case_alpha_and_repeat_preserved(self):
        report = run_experiment(self.service, self.plan, alphas=[0,2], repeats=2)
        self.assertEqual(len(report["rows"]), 12)
        self.assertEqual(report["summary"]["unique_od"], 3)
        self.assertTrue(report["summary"]["checks_passed"])
        self.assertEqual(sum(r["status"] == "endpoint_unmatched" for r in report["rows"]), 4)
        self.assertEqual(sum(r["outcome"] == "sunlit_improved" for r in report["rows"]), 2)
        self.assertEqual(sum(r["outcome"] == "no_sunlit_change" for r in report["rows"]), 6)
        self.assertTrue(all("geometry_3d" not in r["baseline"] for r in report["rows"]))

    def test_mock_and_empty_aggregates_do_not_become_real_results(self):
        report = run_experiment(self.service, self.plan, alphas=[2], repeats=2)
        summary = report["summary"]["by_alpha"][0]
        self.assertEqual(summary["eligible_queries"], 0)
        self.assertEqual(summary["metric_groups"]["computed"]["queries"], 0)
        self.assertEqual(summary["metric_groups"]["mock"]["queries"], 2)
        self.assertEqual(summary["metric_groups"]["empty"]["queries"], 2)
        self.assertEqual(summary["metric_groups"]["mock"]["sunlit_reduction_m"]["mean"], 7)
        self.assertIsNone(report["summary"]["b_precomputation_ms"])

    def test_missing_exposure_and_failures_not_filtered(self):
        report = run_experiment(RoutingService(self.g), self.plan, alphas=[0,2], repeats=1)
        self.assertEqual(len(report["rows"]), 6)
        normal = [r for r in report["rows"] if r["case_id"] == "normal"]
        self.assertTrue(all(r["outcome"] == "exposure_incomplete" for r in normal))
        self.assertTrue(all(r["metrics"]["sunlit_reduction_m"] is None for r in normal))

    def test_unreachable_queries_are_saved(self):
        net = self.g.network
        net.edges = [e for e in net.edges if not e.reversed]
        for attrs in net.source_attributes.values(): attrs["Direction"] = 1
        service = RoutingService(DirectedMultiGraph(net, {}))
        plan = replace(self.plan, cases=(ODCase("reverse", node_id(C), node_id(A)),))
        report = run_experiment(service, plan, alphas=[0,2], repeats=1)
        self.assertTrue(all(r["status"] == "no_path" and r["metrics"] is None for r in report["rows"]))

    def test_formal_experiment_requires_real_complete_snapshot(self):
        for service in (RoutingService(self.g), self.service):
            with self.assertRaises(ContractError): run_experiment(service, self.plan, mode="evaluation")
        records = {sid: replace(record, status="computed") for sid,record in self.snapshot.records.items()}
        # Artificial computed records verify schema restrictions, not B correctness.
        snapshot = replace(self.snapshot, records=records)
        report = run_experiment(RoutingService(self.g, exposure_provider=snapshot), self.plan, alphas=[2], repeats=1, mode="evaluation")
        self.assertEqual(report["summary"]["by_alpha"][0]["eligible_queries"], 1)
        self.assertFalse(report["summary"]["field_validation_complete"])

    def test_profiling_has_failure_phases_and_nested_provider_counts(self):
        report = run_experiment(self.service, self.plan, alphas=[2], repeats=1)
        for row in report["rows"]:
            self.assertTrue(all(math.isfinite(t) and t >= 0 for t in row["timings_ms"].values()))
            baseline = row["baseline"]
            self.assertIn("search_inclusive", baseline["timings_ms"])
            self.assertGreaterEqual(baseline["timings_ms"]["total"], baseline["timings_ms"]["provider_calls_inclusive"])
        normal = report["rows"][0]
        self.assertEqual(normal["baseline"]["provider_reads"] + normal["candidate"]["provider_reads"], 3)
        self.assertEqual(report["rows"][1]["baseline"]["timings_ms"]["search_inclusive"], 0)

    def test_changed_source_or_version_refused(self):
        for changes in ({"network_version":"old"}, {"source_sha256":"b"*64}):
            with self.assertRaises(ContractError): run_experiment(self.service, replace(self.plan, **changes))

    def test_plan_roundtrip_and_invalid_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plan.json"
            path.write_text(json.dumps(self.plan.to_dict()), encoding="utf-8")
            self.assertEqual(load_plan(path), self.plan)
            for changes in ({"cases": []}, {"cases": [self.plan.to_dict()["cases"][0]] * 2}, {"role":"unknown"},
                            {"timestamp":"2026-10-13T12:00:00"}, {"source_sha256":"bad"}, {"extra":True}):
                path.write_text(json.dumps({**self.plan.to_dict(), **changes}), encoding="utf-8")
                with self.subTest(changes=changes), self.assertRaises(ContractError): load_plan(path)

    def test_artifact_hashes_and_refusal_to_overwrite_or_write_gdb(self):
        report = run_experiment(self.service, self.plan, alphas=[2], repeats=1)
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "run"
            manifest = write_experiment(report, target, setup={"b_precomputation_ms":None}, provenance={"test":True})
            self.assertEqual(set(p.name for p in target.iterdir()), {"plan.json","runs.jsonl","summary.json","manifest.json"})
            for name, digest in manifest["file_sha256"].items():
                self.assertEqual(hashlib.sha256((target/name).read_bytes()).hexdigest(), digest)
            self.assertEqual(len((target/"runs.jsonl").read_text(encoding="utf-8").splitlines()), 3)
            with self.assertRaises(ContractError): write_experiment(report, target, setup={}, provenance={})
            with self.assertRaises(ContractError): write_experiment(report, Path(tmp)/"raw.gdb"/"out", setup={}, provenance={})

    def test_cli_sampling_and_saved_plan_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            network = root / "network"
            write_package(self.g.network, SourceData([], {}, "a"*64, {}, []), network)
            args = ["experiment", "--network", str(network), "--timestamp", STAMP.isoformat(), "--sample-count", "4", "--alphas", "0", "2", "--repeats", "1", "--output", str(root/"first")]
            with redirect_stdout(io.StringIO()): self.assertEqual(main(args), 0)
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(["experiment", "--network", str(network), "--plan", str(root/"first/plan.json"), "--alphas", "0", "2", "--repeats", "1", "--output", str(root/"second")]), 0)
            first = [json.loads(s) for s in (root/"first/runs.jsonl").read_text(encoding="utf-8").splitlines()]
            second = [json.loads(s) for s in (root/"second/runs.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual([(r["case_id"],r["alpha"],r["status"],r["baseline"]["edge_ids"]) for r in first],
                             [(r["case_id"],r["alpha"],r["status"],r["baseline"]["edge_ids"]) for r in second])
            with redirect_stdout(io.StringIO()): self.assertEqual(main(args), 2)

    def test_invariant_failures_are_reported_instead_of_silently_accepted(self):
        comparison = self.service.compare(RoutingRequest(
            self.g.network.version, node_id(A), node_id(C), STAMP, alpha=2))
        broken = replace(comparison, candidate=replace(comparison.candidate, cost_m=1000))
        class BadService:
            graph = self.g
            exposure = self.snapshot
            def compare(inner, request): return broken
        plan = replace(self.plan, cases=(self.plan.cases[0],))
        report = run_experiment(BadService(), plan, alphas=[2], repeats=1)
        self.assertFalse(report["summary"]["checks_passed"])
        self.assertIn("candidate objective exceeds feasible baseline objective", report["rows"][0]["invariant_errors"])

    def test_phase_aggregates_keep_denominators_for_missing_candidates(self):
        report = run_experiment(self.service, self.plan, alphas=[2], repeats=1)
        summary = report["summary"]["by_alpha"][0]
        self.assertEqual(summary["phase_ms"]["baseline"]["total"]["n"], 3)
        self.assertEqual(summary["phase_ms"]["candidate"]["total"]["n"], 2)
        self.assertEqual(summary["wall_by_status_ms"]["endpoint_unmatched"]["n"], 1)

    def test_explicit_duplicate_od_keeps_cases_but_counts_distinct_pairs(self):
        plan = replace(self.plan, cases=(self.plan.cases[0], replace(self.plan.cases[0], case_id="same-od-another-case")))
        report = run_experiment(self.service, plan, alphas=[2], repeats=1)
        self.assertEqual(report["summary"]["cases"], 2)
        self.assertEqual(report["summary"]["unique_od"], 1)
        self.assertEqual(len(report["rows"]), 2)


if __name__ == "__main__": unittest.main()
