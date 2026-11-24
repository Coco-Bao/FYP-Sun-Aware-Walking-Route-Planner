"""Fixed shelter comes from explicit source attributes, not solar geometry."""
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from sunroute.shelter import fixed_cover_source


class FixedShelterTests(unittest.TestCase):
    def test_indoor_and_explicitly_covered_bridges_only(self):
        segment = SimpleNamespace(segment_id="s", source_route_id=1)
        for attrs, expected in [
            ({"Location": 2, "WeatherProof": 2}, "indoor"),
            ({"Location": 1, "FeatureType": 2, "WeatherProof": 1}, "covered_footbridge"),
            ({"Location": 1, "FeatureType": 2, "WeatherProof": 2}, None),
            ({"Location": 1, "FeatureType": 2, "WeatherProof": 3}, None),
            ({"Location": 1, "FeatureType": 1, "WeatherProof": 1}, None),
            ({}, None),
        ]:
            with self.subTest(attrs=attrs):
                network = SimpleNamespace(provenance={}, source_attributes={"1": attrs})
                self.assertEqual(fixed_cover_source(segment, network), expected)

    def test_synthetic_connectors_do_not_inherit_parent_shelter(self):
        segment = SimpleNamespace(segment_id="s", source_route_id=1)
        for operation in ("numerical_endpoint_link", "reviewed_endpoint_link"):
            network = SimpleNamespace(provenance={"s": {"operation": operation}},
                                      source_attributes={"1": {"Location": 2}})
            self.assertIsNone(fixed_cover_source(segment, network))
