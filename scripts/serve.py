"""Serve the local API and offline walking-network map."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from sunroute.api import Application, make_server
from sunroute.exposure_io import load_snapshot
from sunroute.network.graph import DirectedMultiGraph
from sunroute.network.io import load_package
from demo_exposure_routes import artificial_graph


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--network", type=Path)
    group.add_argument("--demo", action="store_true", help="artificial geometry and mock exposure")
    parser.add_argument("--exposure", type=Path)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535: parser.error("port must be 0–65535")
    if args.demo and args.exposure: parser.error("--demo already includes artificial exposure")
    if args.demo:
        path = ROOT / "examples/ab-interface-v1.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        graph = artificial_graph(data)
        exposure = load_snapshot(path, network_version=graph.network.version, segment_ids=[s.segment_id for s in graph.network.segments], timestamp=datetime.fromisoformat(data["exposure"]["timestamp"]))
    else:
        network = load_package(args.network)
        graph = DirectedMultiGraph(network, network.related_tables)
        exposure = None
        if args.exposure:
            data = json.loads(args.exposure.read_text(encoding="utf-8"))
            instant = datetime.fromisoformat(data.get("exposure", data)["timestamp"])
            exposure = load_snapshot(args.exposure, network_version=network.version, segment_ids=[s.segment_id for s in network.segments], timestamp=instant)
    server = make_server(Application(graph, exposure, artificial_geometry=args.demo), args.port)
    print(f"Local route map: http://127.0.0.1:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
