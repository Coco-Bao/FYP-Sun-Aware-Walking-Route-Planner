"""Meaningful contract checks for parallel A/B development; standard library only."""
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
sys.path.insert(0,str(ROOT/"scripts"))
from demo_ab_interface import FixtureExposureProvider, load_fixture
from sunroute.contracts import ContractError, ExposureUnavailable, RouteQuery
from sunroute.costs import ExposureWeightedCost


class CostContractTests(unittest.TestCase):
    def setUp(self):
        self.data,self.edges = load_fixture()
        self.query = RouteQuery("fixture-network-v1",datetime.fromisoformat("2026-10-13T12:00:00+08:00"),2)
        self.mock = FixtureExposureProvider(self.data)

    def totals(self, provider, query=None):
        return [sum(provider.get_cost(self.edges[e],query or self.query).cost_m for e in ids)
                for ids in self.data["candidate_routes"]]

    def test_default_optimizes_distance_not_number_of_edges(self):
        self.assertEqual(self.totals(ExposureWeightedCost()),[7,15])
        result = ExposureWeightedCost().get_cost(self.edges["e1-f"],self.query)
        self.assertEqual(result.source,"default_length")
        self.assertIsNone(result.sun_fraction)
        self.assertEqual(result.effective_alpha,0)

    def test_mocked_exposure_changes_preferred_candidate(self):
        self.assertEqual(self.totals(ExposureWeightedCost(self.mock)),[21,15])

    def test_alpha_zero_never_calls_unfinished_b(self):
        class Bomb:
            def get_exposure(self,**kwargs):
                raise AssertionError("B should not be called for baseline cost")
        self.assertEqual(self.totals(ExposureWeightedCost(Bomb(),mode="evaluation"),replace(self.query,alpha=0)),[7,15])

    def test_unimplemented_b_can_fallback_in_development(self):
        class Unfinished:
            def get_exposure(self,**kwargs):
                raise NotImplementedError
        self.assertEqual(self.totals(ExposureWeightedCost(Unfinished())),[7,15])
        with self.assertRaises(ExposureUnavailable):
            self.totals(ExposureWeightedCost(Unfinished(),mode="evaluation"))

    def test_evaluation_rejects_missing_and_mock_data(self):
        with self.assertRaises(ExposureUnavailable):
            self.totals(ExposureWeightedCost(mode="evaluation"))
        with self.assertRaises(ContractError):
            self.totals(ExposureWeightedCost(self.mock,mode="evaluation"))

    def test_real_exposure_and_reverse_direction_share_physical_segment(self):
        self.mock.records = {k:replace(v,status="computed") for k,v in self.mock.records.items()}
        provider = ExposureWeightedCost(self.mock,mode="evaluation")
        self.assertEqual(self.totals(provider),[21,15])
        edge = self.edges["e1-f"]
        reverse = replace(edge,edge_id="e1-r",from_node=edge.to_node,to_node=edge.from_node,reversed=True)
        self.assertEqual(provider.get_cost(edge,self.query).cost_m,provider.get_cost(reverse,self.query).cost_m)

    def test_wrong_version_or_snapshot_is_never_silently_stubbed(self):
        for changed in [replace(self.mock.records["s1"],network_version="other"),
                        replace(self.mock.records["s1"],timestamp=self.query.timestamp+timedelta(minutes=1))]:
            self.mock.records["s1"] = changed
            with self.assertRaises(ContractError):
                ExposureWeightedCost(self.mock).get_cost(self.edges["e1-f"],self.query)

    def test_equivalent_timezones_are_same_instant(self):
        self.mock.records["s1"] = replace(self.mock.records["s1"],timestamp=datetime.fromisoformat("2026-10-13T04:00:00+00:00"))
        self.assertEqual(ExposureWeightedCost(self.mock).get_cost(self.edges["e1-f"],self.query).cost_m,9)

    def test_missing_data_never_becomes_claimed_zero_exposure(self):
        self.mock.records["s1"] = replace(self.mock.records["s1"],status="missing",sun_fraction=None)
        result = ExposureWeightedCost(self.mock).get_cost(self.edges["e1-f"],self.query)
        self.assertIsNone(result.sun_fraction)
        self.assertEqual(result.reason,"exposure_missing")
        with self.assertRaises(ExposureUnavailable):
            ExposureWeightedCost(self.mock,mode="evaluation").get_cost(self.edges["e1-f"],self.query)

    def test_invalid_numeric_inputs_and_naive_times_are_rejected(self):
        for value in [-1,float("nan"),float("inf")]:
            with self.assertRaises(ContractError):
                replace(self.query,alpha=value)
        for value in [-.1,1.1,float("nan"),float("inf")]:
            with self.assertRaises(ContractError):
                replace(self.mock.records["s1"],sun_fraction=value)
        with self.assertRaises(ContractError):
            replace(self.query,timestamp=datetime(2026,10,13,12))


if __name__ == "__main__":
    unittest.main()
