"""HTTP wire contract, existing service behavior and local browser assets."""
import http.client
import json
from pathlib import Path
import sys
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from sunroute.api import Application, make_server
from sunroute.contracts import ExposureRecord
from sunroute.exposure_io import ExposureSnapshot
from sunroute.network.identifiers import node_id
from test_exposure_metrics import fixture, envelope, STAMP, A, C


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.graph = fixture()
        data = envelope(self.graph)
        records = {r["segment_id"]: ExposureRecord(self.graph.network.version, "mock-v1", r["segment_id"], STAMP, r["status"], r["sun_fraction"]) for r in data["records"]}
        self.exposure = ExposureSnapshot(self.graph.network.version, "mock-v1", STAMP, records, frozenset(records))
        self.app = Application(self.graph, self.exposure, artificial_geometry=True)
        self.server = make_server(self.app, 0)
        self.server.RequestHandlerClass.log_message = lambda *args: None
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.close)
        self.request = dict(network_version=self.graph.network.version, origin=node_id(A), destination=node_id(C), timestamp=STAMP.isoformat(), alpha=2)

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def http(self, path, data=None, *, raw=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            body = raw if raw is not None else json.dumps(data) if data is not None else None
            connection.request("POST" if body is not None else "GET", path, body, {"Content-Type": "application/json", **(headers or {})})
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def test_network_retains_vertical_coordinates_and_versions(self):
        code, _, body = self.http("/api/network")
        data = json.loads(body)
        self.assertEqual(code, 200)
        self.assertEqual(data["network_version"], self.graph.network.version)
        self.assertEqual(data["vertical_crs"], "EPSG:5738")
        self.assertEqual(len(data["nodes"][0]["point_3d"]), 3)
        self.assertTrue(data["artificial_geometry"])
        self.assertFalse(data["field_validation_complete"])
        self.assertIsNone(data["shade_map"])
        self.assertEqual(self.http("/api/shade")[0], 404)

    def test_environment_context_does_not_change_route_costs(self):
        environment = dict(network_version=self.graph.network.version, horizontal_crs="EPSG:2326",
                           features=[dict(kind="park",geometry_type="MultiPolygon",geometry_2d=[[[[0,0],[4,0],[4,4],[0,0]]]])])
        app = Application(self.graph,self.exposure,environment_context=environment)
        self.assertEqual(app.map["environment"],environment)
        self.assertEqual(app.query(self.request,compare=True)[1]["candidate"]["edge_ids"],
                         self.app.query(self.request,compare=True)[1]["candidate"]["edge_ids"])
        with self.assertRaisesRegex(ValueError,"different network or CRS"):
            Application(self.graph,self.exposure,environment_context={**environment,"network_version":"old"})

    def test_facility_metadata_preserves_street_identity_and_geometry(self):
        segment = self.graph.network.segments[0]
        attrs = self.graph.network.source_attributes[str(segment.source_route_id)]
        for feature, location, expected in ((2,1,"footbridge"),(4,2,"subway"),(1,2,"indoor")):
            attrs.update(FeatureType=feature,Location=location)
            result = Application.map_segment(segment,self.graph.network,{segment.source_route_id:"street:test"})
            self.assertEqual(result["facility_type"],expected)
            self.assertEqual(result["street_id"],"street:test")
            self.assertEqual(result["geometry_3d"],segment.geometry_3d)
        self.graph.network.provenance[segment.segment_id] = {"operation":"numerical_endpoint_link"}
        attrs["FeatureType"] = 2
        result = Application.map_segment(segment,self.graph.network,{})
        self.assertEqual(result["facility_type"],"ordinary")

    def test_shade_layer_is_bound_to_the_loaded_exposure(self):
        shade = dict(network_version=self.graph.network.version, exposure_version=self.exposure.exposure_version,
                     timestamp=self.exposure.timestamp.isoformat(), sample_spacing_max_3d_m=5,
                     receiver_offset_above_route_m=1.5, counts={"sunlit": 1, "shaded": 0, "uncertain": 0},
                     pieces=[dict(status="sunlit", geometry_2d=[[0, 0], [3, 0]])])
        with self.assertRaisesRegex(Exception, "shade map belongs"):
            Application(self.graph, self.exposure, shade_map={**shade, "network_version": "other"})
        app = Application(self.graph, self.exposure, shade_map=shade)
        server = make_server(app, 0)
        server.RequestHandlerClass.log_message = lambda *args: None
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            conn.request("GET", "/api/shade")
            response = conn.getresponse()
            payload = json.loads(response.read())
            conn.close()
            self.assertEqual(response.status, 200)
            self.assertEqual(payload["pieces"], shade["pieces"])
            self.assertEqual(app.map["shade_map"]["counts"], shade["counts"])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_compare_wire_result_is_mock_and_switches_route(self):
        code, _, body = self.http("/api/compare", self.request)
        data = json.loads(body)
        self.assertEqual(code, 200)
        self.assertEqual(data["baseline"]["distance_m"], 7)
        self.assertEqual(data["candidate"]["distance_m"], 15)
        self.assertEqual(data["metrics"]["evidence"], "mock")
        self.assertFalse(data["metrics"]["evaluation_eligible"])

    def test_single_snapshot_rejects_other_times_before_place_resolution(self):
        self.assertNotIn("exposure_frames", self.app.map)
        for stamp in ("2026-10-13T14:00:00+08:00", "2026-10-13T17:00:00+08:00"):
            request = dict(network_version=self.graph.network.version, origin_place="missing", destination_place="missing",
                           timestamp=stamp, alpha=2)
            code, payload = self.app.query(request, compare=True)
            self.assertEqual((code, payload["status"]), (400, "invalid_input"))
            self.assertIn("instant", payload["message"])

    def test_route_endpoint_and_alpha_zero(self):
        code, _, body = self.http("/api/route", self.request)
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)["distance_m"], 7)
        code, _, body = self.http("/api/compare", {**self.request, "alpha": 0})
        data = json.loads(body)
        self.assertEqual(data["baseline"]["edge_ids"], data["candidate"]["edge_ids"])

    def test_validation_rejects_unknown_missing_bad_alpha_and_naive_time(self):
        for changes in ({"network_version": "old"}, {"alpha": True}, {"alpha": -1}, {"timestamp": "2026-10-13T12:00:00"}, {"timestamp": 7}, {"typo": 1}):
            with self.subTest(changes=changes):
                code, _, body = self.http("/api/compare", {**self.request, **changes})
                self.assertEqual((code, json.loads(body)["status"]), (400, "invalid_input"))
        code, _, _ = self.http("/api/compare", {})
        self.assertEqual(code, 400)

    def test_exposure_instant_and_evaluation_mock_rejected(self):
        for changes in ({"timestamp": "2026-10-13T13:00:00+08:00"}, {"mode": "evaluation"}):
            code, _, body = self.http("/api/compare", {**self.request, **changes})
            self.assertEqual((code, json.loads(body)["status"]), (400, "invalid_input"))

    def test_unknown_node_has_distinct_status(self):
        code, _, body = self.http("/api/compare", {**self.request, "destination": "missing"})
        self.assertEqual((code, json.loads(body)["status"]), (422, "endpoint_unmatched"))

    def test_no_path_returns_baseline_failure_without_fake_metrics(self):
        # Artificial demo features are made one-way by setting every source and
        # retaining forward edges, then instantiate a separate application.
        net = self.graph.network
        net.edges = [e for e in net.edges if not e.reversed]
        for attrs in net.source_attributes.values(): attrs["Direction"] = 1
        app = Application(type(self.graph)(net, {}))
        code, data = app.query({**self.request, "origin": node_id(C), "destination": node_id(A)}, compare=True)
        self.assertEqual((code, data["status"]), (404, "no_path"))
        self.assertIsNone(data["candidate"])
        self.assertIsNone(data["metrics"])

    def test_no_snapshot_has_no_routable_edges(self):
        for mode in ("development", "evaluation"):
            code, data = Application(self.graph).query({**self.request, "mode": mode}, compare=True)
            self.assertEqual((code, data["status"]), (404, "no_path"))
            self.assertIsNone(data["metrics"])

    def test_malformed_duplicate_and_nonfinite_json_rejected(self):
        for raw in ("{", "[]", '{"alpha":NaN}', '{"alpha":1,"alpha":2}', '"text"'):
            with self.subTest(raw=raw):
                code, _, body = self.http("/api/compare", raw=raw)
                self.assertEqual((code, json.loads(body)["status"]), (400, "invalid_input"))

    def test_large_body_and_wrong_content_type_rejected(self):
        self.assertEqual(self.http("/api/compare", raw="x" * 32769)[0], 413)
        self.assertEqual(self.http("/api/compare", self.request, headers={"Content-Type": "text/plain"})[0], 415)

    def test_local_host_and_origin_checks(self):
        self.assertEqual(self.http("/api/network", headers={"Host": "other.example"})[0], 403)
        self.assertEqual(self.http("/api/compare", self.request, headers={"Origin": "https://other.example"})[0], 403)

    def test_static_assets_and_path_allowlist(self):
        for path, kind in (("/", "text/html"), ("/?from=IFC&to=Hong+Kong+Station&alpha=5", "text/html"), ("/app.js", "text/javascript"), ("/i18n.js", "text/javascript"), ("/style.css", "text/css")):
            code, headers, body = self.http(path)
            self.assertEqual(code, 200)
            self.assertTrue(headers["Content-Type"].startswith(kind))
            self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
            self.assertTrue(body)
        self.assertEqual(self.http("/../examples/ab-interface-v1.json")[0], 404)
        self.assertEqual(self.http("/api/unknown")[0], 404)

    def test_repeated_server_cannot_share_the_same_port(self):
        with self.assertRaises(OSError):
            make_server(self.app, self.server.server_port)

    def test_place_search_and_detail_http_contract(self):
        code,_,body=self.http('/api/places?q=demo')
        self.assertEqual(code,200)
        place=json.loads(body)['places'][0]
        code,_,body=self.http('/api/place?place_id='+place['place_id'])
        self.assertEqual(code,200)
        self.assertEqual(json.loads(body)['name'],place['name'])
        self.assertEqual(self.http('/api/places?q=a&q=b')[0],400)
        self.assertEqual(self.http('/api/places?limit=0')[0],400)


if __name__ == "__main__":
    unittest.main()
