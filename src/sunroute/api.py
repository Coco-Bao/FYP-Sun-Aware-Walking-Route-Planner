"""Local HTTP adapter for the shared routing service and offline network map."""
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import socket
import traceback

from .contracts import ContractError, ExposureUnavailable, aware_utc
from .exposure_io import ExposureSnapshot, _constant, _object
from .network.graph import DirectedMultiGraph
from .routing.service import RoutingRequest, RoutingService

WEB = Path(__file__).resolve().parent / "web"
HTTP_STATUS = {"ok": 200, "no_path": 404, "endpoint_unmatched": 422,
               "invalid_input": 400, "exposure_unavailable": 409}


class Application:
    def __init__(self, graph: DirectedMultiGraph, exposure: ExposureSnapshot | None = None, *, artificial_geometry=False):
        if exposure is not None and (exposure.network_version != graph.network.version or exposure.known_segment_ids != frozenset(s.segment_id for s in graph.network.segments)):
            raise ContractError("API exposure must correspond to the loaded network")
        self.graph, self.exposure = graph, exposure
        self.map = dict(network_version=graph.network.version, horizontal_crs="EPSG:2326", vertical_crs="EPSG:5738",
                        artificial_geometry=artificial_geometry, field_validation_complete=False,
                        nodes=[dict(node_id=nid, point_3d=point) for nid, point in sorted(graph.nodes.items())],
                        segments=[dict(segment_id=s.segment_id, geometry_3d=s.geometry_3d) for s in graph.network.segments],
                        exposure=dict(timestamp=exposure.timestamp.isoformat(), exposure_version=exposure.exposure_version,
                                      coverage=exposure.coverage()) if exposure else None)

    def query(self, data, *, compare=False):
        try:
            required = {"network_version", "origin", "destination", "timestamp"}
            optional = {"alpha", "mode", "unknown_policy", "objective"}
            if not isinstance(data, dict) or not required <= data.keys() or set(data) - required - optional:
                raise ContractError("request requires version, origin, destination, timestamp and known optional fields")
            request = RoutingRequest(**{**data, "timestamp": datetime.fromisoformat(data["timestamp"])})
            if self.exposure is not None:
                if aware_utc(request.timestamp) != aware_utc(self.exposure.timestamp):
                    raise ContractError("configured exposure snapshot does not match request instant")
                if request.mode == "evaluation":
                    self.exposure.require_evaluation_ready()
            service = RoutingService(self.graph, exposure_provider=self.exposure)
            result = service.compare(request) if compare else service.route(request)
            return HTTP_STATUS[result.status], result.to_dict()
        except ExposureUnavailable as error:
            return 409, dict(status="exposure_unavailable", message=str(error))
        except (ContractError, ValueError, TypeError) as error:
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
            if self.path == "/api/network":
                self._send(200, application.map)
            elif self.path in {"/", "/app.js", "/style.css"}:
                name, kind = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"), "/style.css": ("style.css", "text/css")}[self.path]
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
