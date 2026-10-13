"""Independent 3D topology, gap repair, multigraph and access integration cases."""
from dataclasses import replace
from datetime import datetime
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from sunroute.contracts import ContractError
from sunroute.network.graph import DirectedMultiGraph
from sunroute.network.identifiers import node_id
from sunroute.network.io import load_package, write_package
from sunroute.network.normalize import SourceFeature, normalize
from sunroute.network.readers import SourceData
from sunroute.network.topology import load_reviewed_connections, refine_topology

STAMP = datetime.fromisoformat("2026-10-13T12:00:00+08:00")


def source(rid,points,**attrs):
    return SourceFeature(rid,(tuple(points),),{"PedestrianRouteID":rid,"Enabled":1,"Direction":0,
        "WeatherProof":2,"Location":1,"FeatureType":1,"FloorID":None,**attrs},rid)


def draft(features):
    return normalize(features,settings={},source_sha256="a"*64)


class TopologyGraphTests(unittest.TestCase):
    def test_t_junction_splits_line_and_conserves_3d_length(self):
        before = draft([source(1,[(0,0,0),(10,0,10)]),source(2,[(5,0,5),(5,4,5)])])
        after = refine_topology(before,tolerance_m=0)
        pieces = [s for s in after.segments if s.source_route_id == 1]
        self.assertEqual(len(pieces),2)
        self.assertAlmostEqual(sum(s.length_m for s in pieces),math.sqrt(200))
        self.assertTrue(DirectedMultiGraph(after,{}).snapshot(STAMP).reachable(node_id((0.,0.,0.)),node_id((5.,4.,5.))))
        self.assertNotEqual(before.version,after.version)

    def test_interior_vertex_and_vertical_lift_junction(self):
        before = draft([source(1,[(0,0,0),(0,0,5),(0,0,10)],FeatureType=10),source(2,[(0,0,5),(3,0,5)])])
        after = refine_topology(before,tolerance_m=0)
        self.assertEqual(after.topology_report["split_parent_count"],1)
        self.assertEqual(sum(s.length_m for s in after.segments if s.source_route_id == 1),10)

    def test_projected_crossings_at_other_heights_do_not_connect(self):
        before = draft([source(1,[(0,0,0),(10,0,0)]),source(2,[(5,0,5),(5,4,5)])])
        after = refine_topology(before)
        self.assertEqual(len(after.segments),2)
        self.assertFalse(DirectedMultiGraph(after,{}).snapshot(STAMP).reachable(node_id((0.,0.,0.)),node_id((5.,4.,5.))))

    def test_interior_interior_crossing_does_not_invent_a_junction(self):
        before = draft([source(1,[(0,0,0),(10,0,0)]),source(2,[(5,-5,0),(5,5,0)])])
        self.assertEqual(len(refine_topology(before).segments),2)

    def test_numerical_gap_is_an_explicit_positive_length_connector(self):
        before = draft([source(1,[(0,0,0),(10,0,0)]),source(2,[(5,0,.0005),(5,4,.0005)])])
        after = refine_topology(before)
        links = [s for s in after.segments if after.provenance[s.segment_id]["operation"] == "numerical_endpoint_link"]
        self.assertEqual(len(links),1)
        self.assertAlmostEqual(links[0].length_m,.0005)
        self.assertEqual(links[0].shelter_class,"unknown")
        original = next(s for s in before.segments if s.source_route_id == 2)
        unchanged = next(s for s in after.segments if s.segment_id == original.segment_id)
        self.assertEqual(unchanged.geometry_3d,original.geometry_3d)
        self.assertTrue(DirectedMultiGraph(after,{}).snapshot(STAMP).reachable(node_id((0.,0.,0.)),node_id((5.,4.,.0005))))

    def test_known_incompatible_floors_require_explicit_review(self):
        before = draft([source(1,[(0,0,0),(10,0,0)],FloorID=1),source(2,[(5,0,.0005),(5,4,.0005)],FloorID=2)])
        after = refine_topology(before)
        self.assertEqual(len(after.segments),2)
        self.assertGreater(after.topology_report["compatibility_rejection_count"],0)

    def test_large_gap_is_pending_and_not_automatically_closed(self):
        before = draft([source(1,[(0,0,0),(5,0,0)]),source(2,[(5,0,.128),(10,0,.128)])])
        after = refine_topology(before)
        self.assertEqual(len(after.segments),2)
        self.assertEqual(after.topology_report["pending_gap_count"],1)
        self.assertFalse(DirectedMultiGraph(after,{}).snapshot(STAMP).reachable(node_id((0.,0.,0.)),node_id((10.,0.,.128))))

    def review(self):
        return {"connection_id":"synthetic-reviewed-gap","from":{"source_route_id":1,"part_index":0,"end":"end","expected_xyz":[5,0,0]},
                "to":{"source_route_id":2,"part_index":0,"end":"start","expected_xyz":[5,0,.128]},
                "direction":1,"max_distance_m":.2,"reviewed_by":"test fixture",
                "review_date":"2026-10-13","evidence":"artificial case, not a field observation"}

    def test_reviewed_gap_is_directional_and_keeps_access_of_both_parents(self):
        before = draft([source(1,[(0,0,0),(5,0,0)]),source(2,[(5,0,.128),(10,0,.128)],AccessTimeID=1)])
        after = refine_topology(before,reviewed_connections=[self.review()])
        tables = {"AccessTime":[{"AccessTimeID":1,"AccessTimeType":"OPEN"}],"AccessTimeDetails":[{"AccessTimeID":1,"DayCode":"ED","FromTime":800,"ToTime":1800}]}
        graph = DirectedMultiGraph(after,tables)
        a,b = node_id((0.,0.,0.)),node_id((10.,0.,.128))
        self.assertTrue(graph.snapshot(STAMP).reachable(a,b))
        self.assertFalse(graph.snapshot(STAMP).reachable(b,a))
        closed = graph.snapshot(datetime.fromisoformat("2026-10-13T20:00:00+08:00"))
        connector = next(e for e in after.edges if after.provenance[e.segment.segment_id]["operation"] == "reviewed_endpoint_link")
        self.assertFalse(closed.edge_access(connector).allowed)
        self.assertEqual(after.topology_report["pending_gap_count"],0)

    def test_stale_review_and_unreviewed_large_tolerance_rejected(self):
        before = draft([source(1,[(0,0,0),(5,0,0)]),source(2,[(5,0,.128),(10,0,.128)])])
        bad = self.review()
        bad["to"]["expected_xyz"] = [5,0,.2]
        with self.assertRaises(ContractError):
            refine_topology(before,reviewed_connections=[bad])
        with self.assertRaises(ContractError):
            refine_topology(before,tolerance_m=.2)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"reviews.json"
            path.write_text(json.dumps({"source_sha256":"wrong","connections":[self.review()]}),encoding="utf-8")
            with self.assertRaises(ContractError):
                load_reviewed_connections(path,before.source_sha256)
        bad_direction = self.review()
        bad_direction["direction"] = 1.0
        with self.assertRaises(ContractError):
            refine_topology(before,reviewed_connections=[bad_direction])

    def test_source_one_way_survives_splitting(self):
        before = draft([source(1,[(0,0,0),(10,0,0)],Direction=1),source(2,[(5,0,0),(5,4,0)])])
        graph = DirectedMultiGraph(refine_topology(before),{})
        a,b = node_id((0.,0.,0.)),node_id((10.,0.,0.))
        self.assertTrue(graph.snapshot(STAMP).reachable(a,b))
        self.assertFalse(graph.snapshot(STAMP).reachable(b,a))

    def test_parallel_edges_are_retained_and_filter_individually(self):
        before = draft([source(1,[(0,0,0),(5,0,0)]),source(2,[(0,0,0),(5,0,0)],AccessTimeID=999)])
        graph = DirectedMultiGraph(refine_topology(before),{})
        origin = node_id((0.,0.,0.))
        self.assertEqual(len(graph.outgoing[origin]),2)
        self.assertEqual(len(graph.snapshot(STAMP).outgoing(origin)),1)
        self.assertEqual(len(graph.snapshot(STAMP,unknown_policy="allow").outgoing(origin)),2)
        with self.assertRaises(ContractError):
            graph.snapshot(STAMP,unknown_policy="error").outgoing(origin)

    def test_stage2_roundtrip_preserves_access_and_rejects_refinement_twice(self):
        before = draft([source(1,[(0,0,0),(10,0,0)]),source(2,[(5,0,.0005),(5,4,.0005)])])
        after = refine_topology(before)
        src = SourceData([],{},before.source_sha256,{},[])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"package"
            write_package(after,src,path)
            loaded = load_package(path)
            self.assertEqual(loaded.segments,after.segments)
            self.assertEqual(loaded.edges,after.edges)
            self.assertEqual(loaded.topology_report,after.topology_report)
        with self.assertRaises(ContractError):
            refine_topology(after)

    def test_row_order_does_not_change_topology_ids_or_version(self):
        features = [source(1,[(0,0,0),(10,0,0)]),source(2,[(5,0,.0005),(5,4,.0005)])]
        a,b = refine_topology(draft(features)),refine_topology(draft(list(reversed(features))))
        self.assertEqual(a.version,b.version)
        self.assertEqual(a.segments,b.segments)
        self.assertEqual(a.edges,b.edges)

    def test_graph_rejects_direction_overrides_on_original_source(self):
        before = draft([source(1,[(0,0,0),(5,0,0)],Direction=1)])
        before.provenance[before.segments[0].segment_id]["direction_override"] = 0
        with self.assertRaises(ContractError):
            DirectedMultiGraph(before,{})

    def test_graph_rejects_connector_without_both_access_provenance(self):
        after = refine_topology(draft([source(1,[(0,0,0),(10,0,0)]),source(2,[(5,0,.0005),(5,4,.0005)])]))
        link = next(s for s in after.segments if after.provenance[s.segment_id]["operation"] == "numerical_endpoint_link")
        after.provenance[link.segment_id].pop("access_route_ids")
        with self.assertRaises(ContractError):
            DirectedMultiGraph(after,{})


if __name__ == "__main__":
    unittest.main()
