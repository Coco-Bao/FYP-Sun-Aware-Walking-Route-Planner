"""Local HTTP adapter for the shared routing service and offline network map."""
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import socket
import traceback
from urllib.parse import parse_qs, urlsplit

from .contracts import ContractError, ExposureUnavailable, aware_utc
from .exposure_io import ExposureSnapshot, _constant, _object
from .network.graph import DirectedMultiGraph
from .routing.service import RoutingRequest, RoutingService
from .places import PlaceCatalog, chinese_place_name, english_place_name
from .routing.endpoints import EndpointUnmatched
from .shelter import fixed_cover_source
from .route_profile import route_profiles

WEB = Path(__file__).resolve().parent / "web"
HTTP_STATUS = {"ok": 200, "no_path": 404, "endpoint_unmatched": 422,
               "invalid_input": 400, "exposure_unavailable": 409}


class Application:
    def __init__(self, graph: DirectedMultiGraph, exposure: ExposureSnapshot | None = None, *, artificial_geometry=False, map_context=None, shade_map=None, environment_context=None, building_access_overrides=None, horizon_frames=None):
        if exposure is not None and (exposure.network_version != graph.network.version or exposure.known_segment_ids != frozenset(s.segment_id for s in graph.network.segments)):
            raise ContractError("API exposure must correspond to the loaded network")
        self.graph, self.exposure = graph, exposure
        self.horizon_frames = horizon_frames
        if horizon_frames is not None and (horizon_frames.network.version != graph.network.version or exposure is None or exposure.exposure_version != horizon_frames.version):
            raise ContractError('horizon provider must match the default network and exposure')
        if map_context is not None and map_context.get("network_version") != graph.network.version:
            raise ContractError("map context belongs to a different network")
        if environment_context is not None and (environment_context.get("network_version") != graph.network.version or environment_context.get("horizontal_crs") != "EPSG:2326"):
            raise ContractError("environment context belongs to a different network or CRS")
        buildings = []
        for building in (map_context or {}).get("buildings", []):
            source_name = building.get("name")
            english = english_place_name(source_name, building.get("name_en"))
            chinese = chinese_place_name(source_name, english)
            buildings.append({**building, "name": chinese, "name_en": english} if chinese or english else building)
        self.places = PlaceCatalog(graph, artificial_geometry=artificial_geometry,
                                  buildings=buildings, building_overrides=building_access_overrides)
        if shade_map is not None and (exposure is None or shade_map.get("network_version") != graph.network.version or shade_map.get("exposure_version") != exposure.exposure_version or shade_map.get("timestamp") != exposure.timestamp.isoformat()):
            raise ContractError("shade map belongs to a different network or exposure snapshot")
        self.shade_map = shade_map
        streets = {rid: p.place_id for p in self.places.places.values() if p.kind == "street" for rid in p.route_ids}
        self.map = dict(network_version=graph.network.version, horizontal_crs="EPSG:2326", vertical_crs="EPSG:5738",
                        ui_version="multilingual-places-v1", map_context_sha256=(map_context or {}).get("features_sha256"),
                        artificial_geometry=artificial_geometry, field_validation_complete=False,
                        nodes=[dict(node_id=nid, point_3d=point) for nid, point in sorted(graph.nodes.items())],
                        segments=[self.map_segment(s, graph.network, streets) for s in graph.network.segments],
                        places=self.places.map_places(), buildings=buildings,
                        environment=environment_context,
                        building_access_policy=dict(version="building-ground-node-v1",radius_m=30,
                                                    overrides=building_access_overrides,connection_in_metrics=False),
                        exposure=dict(timestamp=exposure.timestamp.isoformat(), exposure_version=exposure.exposure_version,
                                      coverage=exposure.coverage()) if exposure else None,
                        shade_map=dict(timestamp=shade_map["timestamp"], sample_spacing_max_3d_m=shade_map["sample_spacing_max_3d_m"],
                                       receiver_offset_above_route_m=shade_map["receiver_offset_above_route_m"], counts=shade_map["counts"]) if shade_map else None)
        if horizon_frames is not None:
            self.map['exposure_model'] = horizon_frames.metadata()

    def shade_at(self, timestamp=None):
        if self.horizon_frames is not None:
            when = datetime.fromisoformat(timestamp) if timestamp is not None else self.exposure.timestamp
            return self.horizon_frames.frame(when)[1]
        if timestamp is not None and (self.exposure is None or aware_utc(datetime.fromisoformat(timestamp)) != aware_utc(self.exposure.timestamp)):
            raise ContractError('configured shade snapshot does not match request instant')
        return self.shade_map

    @staticmethod
    def map_segment(segment, network, streets):
        attrs = network.source_attributes.get(str(segment.source_route_id), {})
        synthetic = network.provenance.get(segment.segment_id, {}).get("operation") in {
            "numerical_endpoint_link", "reviewed_endpoint_link"}
        feature = None if synthetic else attrs.get("FeatureType")
        location = None if synthetic else attrs.get("Location")
        return dict(segment_id=segment.segment_id, geometry_3d=segment.geometry_3d,
                    street_id=streets.get(segment.source_route_id), feature_type=feature,
                    facility_type={2: "footbridge", 4: "subway"}.get(feature, "indoor" if location == 2 else "ordinary"),
                    location=location, shelter_class=segment.shelter_class,
                    fixed_cover_source=fixed_cover_source(segment, network))

    def query(self, data, *, compare=False):
        try:
            named = isinstance(data, dict) and ("origin_place" in data or "destination_place" in data)
            required = {"network_version", "timestamp"} | ({"origin_place", "destination_place"} if named else {"origin", "destination"})
            optional = {"alpha", "mode", "unknown_policy", "objective"}
            if named: optional |= {"origin_entry", "destination_entry"}
            if not isinstance(data, dict) or not required <= data.keys() or set(data) - required - optional:
                raise ContractError("request requires version, origin, destination, timestamp and known optional fields")
            values = {**data, "timestamp": datetime.fromisoformat(data["timestamp"])}
            aware_utc(values['timestamp'])
            if values['network_version'] != self.graph.network.version:
                raise ContractError('request network version does not match loaded network')
            if self.horizon_frames is not None:
                exposure, shade = self.horizon_frames.frame(values['timestamp'])
            else:
                exposure, shade = self.exposure, self.shade_map
            if exposure is not None and aware_utc(values["timestamp"]) != aware_utc(exposure.timestamp):
                raise ContractError("configured exposure snapshot does not match request instant")
            service = RoutingService(self.graph, exposure_provider=exposure)
            endpoints = None
            if named:
                if values["network_version"] != self.graph.network.version:
                    raise ContractError("request network version does not match loaded network")
                snapshot = service.routing_snapshot(values["timestamp"], values.get("unknown_policy", "exclude"), exposure)
                endpoints = {}
                for role in ("origin", "destination"):
                    pid, entry = values.pop(role + "_place"), values.pop(role + "_entry", None)
                    values[role], endpoints[role] = self.places.resolve(pid, snapshot, role, entry)
            request = RoutingRequest(**values)
            if exposure is not None:
                if request.mode == "evaluation":
                    exposure.require_evaluation_ready()
            result = service.compare(request) if compare else service.route(request)
            payload = result.to_dict()
            if shade is not None and result.status == 'ok':
                routes = dict(baseline=result.baseline, candidate=result.candidate) if compare else dict(route=result)
                payload['route_exposure'] = route_profiles(routes, self.graph, shade)
            if endpoints is not None: payload["endpoints"] = endpoints
            return HTTP_STATUS[result.status], payload
        except EndpointUnmatched as error:
            return 422, dict(status="endpoint_unmatched", message=str(error))
        except ExposureUnavailable as error:
            return 409, dict(status="exposure_unavailable", message=str(error))
        except (ContractError, ValueError, TypeError, OverflowError) as error:
            return 400, dict(status="invalid_input", message=str(error))


def make_server(application: Application, port: int = 8765) -> HTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def _send(self, status, body, content_type="application/json; charset=utf-8"):
            if content_type.startswith("application/json"):
                body = json.dumps(body, ensure_ascii=False, allow_nan=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def _local(self):
            hosts = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
            host = self.headers.get("Host")
            origin = self.headers.get("Origin")
            if host not in hosts or origin is not None and origin != f"http://{host}":
                self._send(403, dict(status="invalid_input", message="local same-origin requests only"))
                return False
            return True

        def do_GET(self):
            if not self._local(): return
            url = urlsplit(self.path)
            if url.path in {"/api/places", "/api/place"}:
                try:
                    params = parse_qs(url.query, keep_blank_values=True)
                    allowed = {"q", "limit"} if url.path == "/api/places" else {"place_id"}
                    if set(params) - allowed or any(len(v) != 1 for v in params.values()):
                        raise ContractError("invalid place query parameters")
                    if url.path == "/api/places":
                        self._send(200, dict(places=application.places.search(params.get("q", [""])[0], int(params.get("limit", ["12"])[0]))))
                    else:
                        self._send(200, application.places.detail(params.get("place_id", [""])[0]))
                except EndpointUnmatched as error:
                    self._send(404, dict(status="endpoint_unmatched", message=str(error)))
                except (ValueError, TypeError) as error:
                    self._send(400, dict(status="invalid_input", message=str(error)))
                return
            if self.path == "/api/network":
                self._send(200, application.map)
            elif url.path == "/api/shade":
                try:
                    params = parse_qs(url.query, keep_blank_values=True)
                    if set(params) - {'timestamp'} or any(len(v) != 1 or not v[0] for v in params.values()):
                        raise ContractError('invalid shade query parameters')
                    shade = application.shade_at(params.get('timestamp', [None])[0])
                    if shade is None:
                        self._send(404, dict(status='not_found', message='no shade layer configured'))
                    else:
                        self._send(200, shade)
                except (ContractError, ValueError, TypeError, OverflowError) as error:
                    self._send(400, dict(status='invalid_input', message=str(error)))
            elif url.path in {"/", "/app.js", "/route-profile.js", "/date-time-picker.js", "/shade-loader.js", "/label-layout.js", "/i18n.js", "/style.css"}:
                name, kind = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"), "/route-profile.js": ("route-profile.js", "text/javascript"), "/date-time-picker.js": ("date-time-picker.js", "text/javascript"), "/shade-loader.js": ("shade-loader.js", "text/javascript"), "/label-layout.js": ("label-layout.js", "text/javascript"), "/i18n.js": ("i18n.js", "text/javascript"), "/style.css": ("style.css", "text/css")}[url.path]
                self._send(200, (WEB / name).read_bytes(), kind + "; charset=utf-8")
            else:
                self._send(404, dict(status="not_found", message="unknown endpoint"))

        def do_POST(self):
            if not self._local(): return
            if self.path not in {"/api/route", "/api/compare"}:
                self._send(404, dict(status="not_found", message="unknown endpoint")); return
            if self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
                self._send(415, dict(status="invalid_input", message="Content-Type must be application/json")); return
            raw_length = self.headers.get("Content-Length", "")
            if not raw_length.isdigit() or not 0 < int(raw_length) <= 32768 or self.headers.get("Transfer-Encoding"):
                # Drain small oversized bodies before closing. Unread request
                # bytes can otherwise reset the Windows socket before 413 arrives.
                if raw_length.isascii() and raw_length.isdigit() and 32768 < int(raw_length) <= 65536 and not self.headers.get("Transfer-Encoding"):
                    self.rfile.read(int(raw_length))
                self._send(413, dict(status="invalid_input", message="JSON body must be 1–32768 bytes")); return
            try:
                data = json.loads(self.rfile.read(int(raw_length)).decode("utf-8"), object_pairs_hook=_object, parse_constant=_constant)
                status, body = application.query(data, compare=self.path == "/api/compare")
                self._send(status, body)
            except (UnicodeError, ValueError) as error:
                self._send(400, dict(status="invalid_input", message=str(error)))
            except Exception:
                traceback.print_exc()
                self._send(500, dict(status="internal_error", message="routing failed; inspect server log"))

        def setup(self):
            super().setup()
            self.connection.settimeout(15)

    class LocalHTTPServer(HTTPServer):
        # Windows SO_REUSEADDR may permit two listeners on one port, causing
        # requests to reach different app instances after a repeated launch.
        allow_reuse_address = os.name != "nt"

        def server_bind(self):
            if os.name == "nt":
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            super().server_bind()

    return LocalHTTPServer(("127.0.0.1", port), Handler)
