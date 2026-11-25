"""Demo building targets must use nearby ground nodes without modifying the graph."""
from datetime import datetime
import unittest

from test_topology_graph import source, draft
from sunroute.network.graph import DirectedMultiGraph
from sunroute.network.identifiers import node_id
from sunroute.places import PlaceCatalog
from sunroute.api import Application
from sunroute.contracts import ExposureRecord
from sunroute.exposure_io import ExposureSnapshot
from sunroute.routing.endpoints import EndpointUnmatched

STAMP = datetime.fromisoformat("2026-10-13T12:00:00+08:00")
BUILDING = dict(building_id=99,name="萬興大廈",name_en="Man Hing Commercial Building",
                geometry_2d=[[[[0,0],[10,0],[10,10],[0,10],[0,0]]]])


def graph():
    net = draft([source(1,[(-2,5,50),(-2,15,50)],StreetNameTC="地面街道"),
                 source(2,[(-.1,5,60),(-.1,15,60)],FeatureType=2),
                 source(3,[(-.2,5,40),(-.2,15,40)],FeatureType=4,Location=2),
                 source(4,[(5,5,50),(6,5,50)]),  # Incorrectly labelled ground nodes inside building.
                 source(5,[(100,0,50),(110,0,50)])])
    return DirectedMultiGraph(net,{})


class BuildingAccessTests(unittest.TestCase):
    def test_translated_building_names_match_map_search_and_access(self):
        g=graph()
        for source_name,chinese,english in (("100QRC","皇后大道中100號","100QRC"),
                                            ("大會堂","大會堂","City Hall")):
            with self.subTest(source_name=source_name):
                building={**BUILDING,"name":source_name,"name_en":""}
                context=dict(network_version=g.network.version,buildings=[building])
                app=Application(g,map_context=context)
                displayed=app.map["buildings"][0]
                self.assertEqual((displayed["name"],displayed["name_en"]),(chinese,english))
                for query in (chinese,english):
                    place=app.places.search(query)[0]
                    self.assertEqual((place["name"],place["name_en"]),(chinese,english))
                    self.assertIsNotNone(place["suggested_entry"])
                self.assertEqual(building["name"],source_name)  # Source context is unchanged.

    def test_search_and_boundary_match_preserve_nonzero_ground_height(self):
        g=graph(); c=PlaceCatalog(g,buildings=[BUILDING]); before=len(g.nodes),len(g.edges)
        for query in ("万兴大厦","萬興大廈","Man Hing Commercial Building"):
            self.assertEqual(c.search(query)[0]["place_id"],"building:99")
            self.assertTrue(c.search(query)[0]["exact_match"])
        pid,detail=c.resolve("building:99",g.snapshot(STAMP),"origin")
        self.assertEqual(pid,node_id((-2.,5.,50.)))
        self.assertEqual(detail["entry"]["boundary_distance_m"],2)
        self.assertEqual(detail["entry"]["method"],"nearby_ground_node")
        self.assertFalse(detail["entry"]["connection_in_metrics"])
        self.assertIsNone(detail["point_3d"][2])
        self.assertEqual((len(g.nodes),len(g.edges)),before)

    def test_no_candidates_remains_searchable_without_forced_connection(self):
        g=graph(); b={**BUILDING,"geometry_2d":[[[[1000,0],[1010,0],[1010,10],[1000,10],[1000,0]]]]}
        c=PlaceCatalog(g,buildings=[b]);self.assertIsNone(c.search("万兴大厦")[0]["suggested_entry"])
        with self.assertRaises(EndpointUnmatched):c.resolve("building:99",g.snapshot(STAMP),"origin")

    def test_resolution_filters_access_and_respects_direction(self):
        net=draft([source(1,[(-1,5,50),(-1,20,50)],AccessTimeID=77),
                   source(2,[(-2,5,50),(-2,15,50)],Direction=1)])
        g=DirectedMultiGraph(net,{}); c=PlaceCatalog(g,buildings=[BUILDING])
        self.assertEqual(c.resolve("building:99",g.snapshot(STAMP),"origin")[0],node_id((-2.,5.,50.)))
        self.assertEqual(c.resolve("building:99",g.snapshot(STAMP),"destination")[0],node_id((-2.,15.,50.)))

    def test_existing_source_relationship_takes_priority(self):
        net=draft([source(1,[(0,0,70),(10,0,70)],BuildingID_1=99,Location=2),
                   source(2,[(-1,5,50),(-1,15,50)])])
        net.related_tables={"PedRouteRelBldgPoly":[dict(BuildingID=99,ChineseName="萬興大廈",EnglishName="Man Hing Commercial Building")]}
        g=DirectedMultiGraph(net,net.related_tables);c=PlaceCatalog(g,buildings=[BUILDING])
        nid,detail=c.resolve("building:99",g.snapshot(STAMP),"origin")
        self.assertEqual(g.nodes[nid][2],70)
        self.assertEqual(detail["entry"]["method"],"source_relation_existing_node")

    def test_manual_override_is_version_bound_and_cannot_target_bridge(self):
        g=graph();nid=node_id((-2.,15.,50.))
        config=dict(network_version=g.network.version,buildings={"99":dict(node_id=nid,note="Demo selection")})
        c=PlaceCatalog(g,buildings=[BUILDING],building_overrides=config)
        self.assertEqual(c.resolve("building:99",g.snapshot(STAMP),"origin")[0],nid)
        self.assertEqual(c.search("万兴大厦")[0]["access_method"],"manual_ground_node")
        with self.assertRaisesRegex(ValueError,"network_version"):
            PlaceCatalog(g,buildings=[BUILDING],building_overrides={**config,"network_version":"old"})
        config["buildings"]["99"]["node_id"]=node_id((-.1,5.,60.))
        with self.assertRaisesRegex(ValueError,"outdoor footpath"):
            PlaceCatalog(g,buildings=[BUILDING],building_overrides=config)

    def test_api_routes_and_metrics_start_at_matched_node(self):
        g=graph();records={s.segment_id:ExposureRecord(g.network.version,"test",s.segment_id,STAMP,"computed",0.5) for s in g.network.segments}
        exposure=ExposureSnapshot(g.network.version,"test",STAMP,records,frozenset(records))
        app=Application(g,exposure,map_context=dict(network_version=g.network.version,buildings=[BUILDING]))
        result=app.query(dict(network_version=g.network.version,origin_place="building:99",destination_place=app.places.search("地面街道")[0]["place_id"],
                              destination_entry=node_id((-2.,15.,50.)),timestamp=STAMP.isoformat(),alpha=2),compare=True)
        self.assertEqual(result[0],200)
        self.assertEqual(result[1]["baseline"]["distance_m"],10)
        self.assertEqual(result[1]["baseline"]["sunlit_distance_m"],5)
