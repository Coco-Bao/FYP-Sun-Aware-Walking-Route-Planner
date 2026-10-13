"""Behavior tests for draft preparation; no GIS dependencies or source data needed."""
from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from sunroute.config import PrepareConfig
from sunroute.contracts import ContractError, Segment
from sunroute.network.io import load_package, write_package
from sunroute.network.normalize import SourceFeature, normalize
from sunroute.network.readers import SourceData


def feature(route_id=1, points=((0,0,3),(3,0,7)), **attributes):
    return SourceFeature(route_id, (points,), {"PedestrianRouteID":route_id, "Direction":0,
        "Enabled":1, "WeatherProof":1, "Location":1, "Gradient":0, **attributes}, route_id)


class NetworkPrepareTests(unittest.TestCase):
    def prepare(self, features=None, **kwargs):
        return normalize(features or [feature()], settings={"routing_buffer_m":250},
                         source_sha256=kwargs.get("source_sha256", "a"*64))

    def test_length_is_3d_not_projected_length(self):
        result = self.prepare()
        self.assertEqual(result.segments[0].length_m,5)
        self.assertEqual(result.segments[0].geometry_3d,((0.,0.,3.),(3.,0.,7.)))
        self.assertEqual(result.segments[0].shelter_class,"candidate_covered")

    def test_bidirectional_edges_share_one_physical_segment(self):
        result = self.prepare()
        forward, reverse = result.edges
        self.assertEqual(len(result.segments),1)
        self.assertIs(forward.segment,reverse.segment)
        self.assertNotEqual(forward.edge_id,reverse.edge_id)
        self.assertEqual((forward.from_node,forward.to_node),(reverse.to_node,reverse.from_node))
        self.assertTrue(reverse.reversed)

    def test_one_way_codes_preserve_drawn_direction(self):
        forward = self.prepare([feature(Direction=1)]).edges[0]
        backward = self.prepare([feature(Direction=-1)]).edges[0]
        self.assertEqual(forward.from_node,backward.to_node)
        self.assertEqual(forward.to_node,backward.from_node)
        self.assertTrue(backward.reversed)

    def test_disabled_excluded_but_attributes_and_issue_retained(self):
        result = self.prepare([feature(),feature(2,Enabled=2)])
        self.assertEqual(len(result.segments),1)
        self.assertIn("2",result.source_attributes)
        self.assertIn("disabled_route_excluded",[i["code"] for i in result.issues])

    def test_multipart_does_not_invent_a_link_between_parts(self):
        route = replace(feature(),parts=(((0,0,3),(3,0,7)),((100,0,3),(103,0,7))))
        result = self.prepare([route])
        self.assertEqual(len(result.segments),2)
        self.assertEqual(len(result.nodes),4)
        self.assertEqual([s.length_m for s in result.segments],[5,5])

    def test_xy_coincidence_at_different_heights_does_not_merge(self):
        result = self.prepare([feature(points=((0,0,3),(3,0,3))),feature(2,points=((0,0,8),(3,0,8)))])
        self.assertEqual(len(result.nodes),4)

    def test_actual_identical_3d_endpoints_are_shared(self):
        result = self.prepare([feature(points=((0,0,3),(3,0,3))),feature(2,points=((3,0,3),(3,4,3)))])
        self.assertEqual(len(result.nodes),3)

    def test_vertical_segment_is_not_dropped_as_zero_2d_length(self):
        result = self.prepare([feature(points=((0,0,3),(0,0,8)))])
        self.assertEqual(result.segments[0].length_m,5)
        self.assertEqual(len(result.nodes),2)

    def test_id_and_version_do_not_depend_on_row_order(self):
        routes = [feature(),feature(2,points=((20,0,3),(23,0,7)))]
        a,b = self.prepare(routes),self.prepare(list(reversed(routes)))
        self.assertEqual(a.version,b.version)
        self.assertEqual([s.segment_id for s in a.segments],[s.segment_id for s in b.segments])

    def test_version_changes_for_source_or_semantic_changes(self):
        base = self.prepare()
        for result in [self.prepare(source_sha256="b"*64),self.prepare([feature(Direction=1)]),
                       self.prepare([feature(points=((0,0,3),(3,0,8)))])]:
            self.assertNotEqual(base.version,result.version)

    def test_unknown_cover_is_recorded_not_assumed_shaded(self):
        result = self.prepare([feature(WeatherProof=None)])
        self.assertEqual(result.segments[0].shelter_class,"unknown")
        self.assertIn("unknown_weatherproof_code",[i["code"] for i in result.issues])

    def test_duplicate_ids_bad_codes_and_missing_z_fail(self):
        for routes in [[feature(),feature()], [feature(Direction=None)], [feature(Enabled=True)],
                       [feature(points=((0,0),(3,0)))], [feature(points=((0,0,3),(0,0,3)))],
                       [feature(points=((0,0,3),(float("nan"),0,3)))]]:
            with self.subTest(routes=routes), self.assertRaises(ContractError):
                self.prepare(routes)

    def test_output_matches_contract_and_refuses_overwrite(self):
        prepared = self.prepare()
        source = SourceData([feature()],{},prepared.source_sha256,{},[])
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory)/"prepared"
            manifest = write_package(prepared,source,destination)
            payload = json.loads((destination/"network.json").read_text(encoding="utf-8"))
            self.assertFalse(payload["topology_validated"])
            self.assertEqual(payload["interface_version"],"1.0")
            segment = payload["network"]["segments"][0]
            segment["geometry_3d"] = tuple(tuple(p) for p in segment["geometry_3d"])
            parsed = Segment(network_version=prepared.version,**segment)
            self.assertEqual(parsed,prepared.segments[0])
            self.assertEqual(manifest["counts"]["directed_edges"],2)
            restored = load_package(destination)
            self.assertEqual(restored.version,prepared.version)
            self.assertEqual(restored.segments,prepared.segments)
            self.assertEqual(restored.edges,prepared.edges)
            with self.assertRaises(ContractError):
                write_package(prepared,source,destination)
            with self.assertRaises(ContractError):
                write_package(prepared,source,Path(directory)/"raw.gdb"/"output")

    def test_corrupted_package_and_incomplete_output_fail_loading(self):
        prepared = self.prepare()
        source = SourceData([feature()],{},prepared.source_sha256,{},[])
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory)/"prepared"
            write_package(prepared,source,destination)
            (destination/"network.json").write_text("{}",encoding="utf-8")
            with self.assertRaisesRegex(ContractError,"checksum"):
                load_package(destination)
            with self.assertRaises(ContractError):
                load_package(Path(directory)/"unfinished")

    def test_loader_rejects_incorrect_edge_orientation_even_with_updated_checksum(self):
        import hashlib
        prepared = self.prepare()
        source = SourceData([feature()],{},prepared.source_sha256,{},[])
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory)/"prepared"
            write_package(prepared,source,destination)
            path = destination/"network.json"
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["network"]["edges"][0]["reversed"] = True
            path.write_text(json.dumps(payload),encoding="utf-8")
            manifest_path = destination/"manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["file_sha256"]["network.json"] = hashlib.sha256(path.read_bytes()).hexdigest()
            manifest_path.write_text(json.dumps(manifest),encoding="utf-8")
            with self.assertRaisesRegex(ContractError,"endpoints"):
                load_package(destination)


class ConfigTests(unittest.TestCase):
    def test_checked_in_configuration_loads_without_personal_paths(self):
        config = PrepareConfig.load(ROOT/"config/study-area.json")
        self.assertEqual(config.routing_buffer_m,250)
        self.assertFalse(Path(config.pedestrian_gdb).is_absolute())

    def test_invalid_bounds_buffer_and_source_paths_rejected(self):
        good = PrepareConfig((114.154,22.2795,114.1625,22.287))
        for kwargs in [{"bbox_wgs84":(114.2,22.28,114.1,22.29)}, {"bbox_wgs84":(114.1,22.2,float("nan"),22.3)},
                       {"routing_buffer_m":-1}, {"routing_buffer_m":True},
                       {"pedestrian_gdb":"../outside.gdb"}, {"pedestrian_gdb":False},
                       {"topology_mode":"snap_everything"}, {"junction_tolerance_m":.2},
                       {"junction_tolerance_m":True}]:
            with self.subTest(kwargs=kwargs),self.assertRaises(ContractError):
                replace(good,**kwargs)

    def test_unknown_configuration_fields_fail_instead_of_being_ignored(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"config.json"
            path.write_text(json.dumps({"bbox_wgs84":[114.1,22.2,114.2,22.3],"routing_bufffer_m":100}),encoding="utf-8")
            with self.assertRaises(ContractError):
                PrepareConfig.load(path)


if __name__ == "__main__":
    unittest.main()
