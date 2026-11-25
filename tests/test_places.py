"""Source-backed place names, aliases and directed multi-level access."""
from datetime import datetime
from pathlib import Path
import re
import unittest
from test_topology_graph import source, draft
from sunroute.api import Application
from sunroute.exposure_io import ExposureSnapshot
from sunroute.contracts import ContractError, ExposureRecord
from sunroute.network.graph import DirectedMultiGraph
from sunroute.network.identifiers import node_id
from sunroute.places import PlaceCatalog
from sunroute.name_variants import TO_SIMPLIFIED
from sunroute.routing.endpoints import EndpointUnmatched

STAMP=datetime.fromisoformat("2026-10-13T12:00:00+08:00")


def place_graph():
    # Same XY at different heights, but only the actual related source is IFC.
    net=draft([source(1,[(0,0,10),(10,0,10)],SiteID=1,FloorID=5),
               source(2,[(10,0,10),(20,0,10)],TerminalID=2,StreetNameTC="德輔道中",StreetNameEN="Des Voeux Road Central"),
               source(3,[(0,0,0),(10,0,0)],BuildingID_1=9)])
    net.related_tables={"PedRouteRelSitePoly":[{"SiteID":1,"ChineseName":"國際金融中心","EnglishName":"International Finance Centre"}],
        "PedRouteRelTerminalPoly":[{"TerminalID":2,"ChineseName":"香港站","EnglishName":"Hong Kong Station"}],
        "PedRouteRelBldgPoly":[{"BuildingID":9,"ChineseName":"另一棟樓","EnglishName":"Other Building"}],
        "PedRouteRelFloorPoly":[{"FloorID":5,"ChineseName":"一樓","EnglishName":"1/F"}]}
    return DirectedMultiGraph(net,net.related_tables)


class PlaceTests(unittest.TestCase):
    def test_bridge_pois_group_connected_routes_but_preserve_levels(self):
        net = draft([source(1,[(0,0,10),(10,0,10)],FeatureType=2,StreetNameTC="測試街"),
                     source(2,[(10,0,10),(20,0,10)],FeatureType=2),
                     source(3,[(0,0,20),(10,0,20)],FeatureType=2),
                     source(4,[(20,0,10),(30,0,10)],FeatureType=4)])
        graph = DirectedMultiGraph(net,{})
        catalog = PlaceCatalog(graph)
        bridges = [p for p in catalog.places.values() if p.kind == "footbridge"]
        self.assertEqual(len(bridges),2)
        self.assertIn(frozenset({1,2}),[p.route_ids for p in bridges])
        self.assertTrue(catalog.search("天桥"))
        self.assertTrue(any(p.kind == "subway" for p in catalog.places.values()))
        for p in bridges:
            _, detail = catalog.resolve(p.place_id,graph.snapshot(STAMP),"origin")
            self.assertIn(detail["entry"]["entry_id"],p.node_ids)

    def setUp(self):
        self.graph=place_graph(); self.catalog=PlaceCatalog(self.graph)

    def test_ifc_alias_and_chinese_variants(self):
        for q in ("IFC","ifc","国际金融中心","國際金融中心","international finance centre"):
            result=self.catalog.search(q)
            self.assertEqual(result[0]["place_id"],"site:1")
            self.assertTrue(result[0]["exact_match"])
            self.assertEqual(result[0]["name"],"國際金融中心")
            self.assertEqual(result[0]["name_en"],"International Finance Centre")

    def test_station_english_prefix_and_simplified_street(self):
        self.assertEqual(self.catalog.search("hong kong st")[0]["name"],"香港站")
        self.assertEqual(self.catalog.search("德辅道中")[0]["kind"],"street")
        self.assertFalse(self.catalog.search("unrelatedname"))

    def test_resolution_uses_relation_not_nearest_xy(self):
        nid, detail=self.catalog.resolve("site:1",self.graph.snapshot(STAMP),"origin")
        self.assertEqual(self.graph.nodes[nid][2],10)
        self.assertNotEqual(nid,node_id((0.,0.,0.)))
        self.assertEqual(detail["name"],"國際金融中心")
        self.assertFalse(detail["entry"]["field_verified"])
        self.assertIn("一樓",detail["entry"]["label"])
        self.assertEqual(detail["entry"]["access_details"][0]["floor_en"],"1/F")

    def test_entry_membership_and_unknown_place_rejected(self):
        with self.assertRaises(EndpointUnmatched): self.catalog.resolve("missing",self.graph.snapshot(STAMP),"origin")
        with self.assertRaises(EndpointUnmatched): self.catalog.resolve("site:1",self.graph.snapshot(STAMP),"origin",node_id((0.,0.,0.)))

    def test_no_names_does_not_invent_real_places(self):
        net=draft([source(1,[(0,0,0),(1,0,0)])]); graph=DirectedMultiGraph(net,{})
        self.assertFalse(PlaceCatalog(graph).places)
        self.assertTrue(all(p.name.startswith("示例地点") for p in PlaceCatalog(graph,artificial_geometry=True).places.values()))

    def test_search_validation(self):
        for q,limit in (("x"*101,12),("ifc",0),("ifc",31),("ifc",True)):
            with self.assertRaises(ContractError): self.catalog.search(q,limit)

    def test_displayed_simplified_names_remain_searchable(self):
        self.assertEqual(self.catalog.search("另一栋楼")[0]["name"],"另一棟樓")
        source=(Path(__file__).resolve().parents[1]/"src/sunroute/web/i18n.js").read_text(encoding="utf-8")
        pairs=re.search(r'const variants="([^"]+)";',source).group(1).split()
        self.assertEqual(TO_SIMPLIFIED,str.maketrans({pair[0]:pair[1] for pair in pairs}))

    def test_named_api_keeps_names_and_rejects_mixed_endpoints(self):
        network = self.graph.network
        records = {s.segment_id: ExposureRecord(network.version, "fixture", s.segment_id, STAMP, "computed", 0)
                   for s in network.segments}
        app = Application(self.graph, ExposureSnapshot(network.version, "fixture", STAMP, records, frozenset(records)))
        request=dict(network_version=self.graph.network.version,origin_place="site:1",destination_place="station:2",timestamp=STAMP.isoformat())
        self.assertEqual(Application(self.graph).query(request,compare=True)[0],422)
        code,result=app.query(request,compare=True)
        self.assertEqual(code,200)
        self.assertEqual(result["endpoints"]["origin"]["name"],"國際金融中心")
        self.assertEqual(result["endpoints"]["destination"]["name"],"香港站")
        self.assertEqual(app.query({**request,"origin":"node"})[0],400)
        self.assertEqual(app.query({**request,"origin_place":"missing"})[0],422)

    def test_place_context_must_match_network(self):
        with self.assertRaises(ContractError): Application(self.graph,map_context={"network_version":"old"})

    def test_one_way_access_uses_role_and_not_only_outgoing(self):
        net=self.graph.network
        net.edges=[e for e in net.edges if not e.reversed]
        for attrs in net.source_attributes.values(): attrs["Direction"]=1
        graph=DirectedMultiGraph(net,net.related_tables); catalog=PlaceCatalog(graph)
        end=node_id((20.,0.,10.))
        _,detail=catalog.resolve("station:2",graph.snapshot(STAMP),"destination",end)
        self.assertEqual(detail["entry"]["entry_id"],end)
        with self.assertRaises(EndpointUnmatched): catalog.resolve("station:2",graph.snapshot(STAMP),"origin",end)

    def test_closed_place_cannot_borrow_open_outside_road(self):
        net=self.graph.network
        net.source_attributes['1']['AccessTimeID']=10
        tables={**net.related_tables,'AccessTime':[{'AccessTimeID':10,'AccessTimeType':'CLOSE'}],
                'AccessTimeDetails':[{'AccessTimeID':10,'DayCode':'ED','FromTime':0,'ToTime':2359}]}
        graph=DirectedMultiGraph(net,tables); catalog=PlaceCatalog(graph)
        with self.assertRaises(EndpointUnmatched):catalog.resolve('site:1',graph.snapshot(STAMP),'origin')


if __name__=="__main__":unittest.main()
