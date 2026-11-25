"""Serve the local API and offline walking-network map."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import sys
import os
import webbrowser
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from sunroute.api import Application, make_server
from sunroute.exposure_io import load_snapshot
from sunroute.network.graph import DirectedMultiGraph
from sunroute.network.io import load_package
from sunroute.shade_map import load_shade_map
from sunroute.environment import load_environment
from demo_exposure_routes import artificial_graph


def open_map_browser(url):
    chrome_paths = [Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Google/Chrome/Application/chrome.exe",
                    Path(os.environ.get("LOCALAPPDATA", ".")) / "Google/Chrome/Application/chrome.exe"]
    chrome = next((path for path in chrome_paths if path.is_file()), None)
    if chrome:
        webbrowser.BackgroundBrowser(str(chrome)).open(url)
    else:
        webbrowser.open(url)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--network", type=Path)
    group.add_argument("--demo", action="store_true", help="artificial geometry and mock exposure")
    parser.add_argument("--exposure", type=Path)
    parser.add_argument('--horizon', type=Path, help='complete horizon package; generates date/time frames on demand')
    parser.add_argument('--timestamp', help='initial horizon display timestamp, including timezone')
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open-browser", action="store_true", help="open Chrome when installed, otherwise the default browser")
    parser.add_argument("--map-context", type=Path, help="optional version-bound regional building outlines")
    parser.add_argument("--environment-context", type=Path, help="optional version-bound environment polygons and shoreline")
    parser.add_argument("--building-access-overrides", type=Path, help="optional version-bound manual building-to-ground-node mappings")
    parser.add_argument("--shade-output", type=Path, help="route-height-shadow pilot output directory (summary.json and samples.csv)")
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535: parser.error("port must be 0–65535")
    if args.demo and args.exposure: parser.error("--demo already includes artificial exposure")
    if args.horizon and (args.demo or args.exposure or args.shade_output):
        parser.error('--horizon requires a real network and cannot be combined with --demo, --exposure or --shade-output')
    if args.timestamp and not args.horizon:
        parser.error('--timestamp requires --horizon')
    if args.shade_output and (args.demo or not args.exposure): parser.error("--shade-output requires a real network and --exposure")
    if not args.demo and args.network is None:
        local_network = ROOT / "data/processed/batch-2"
        if (local_network / "manifest.json").is_file():
            args.network = local_network
        else:
            if args.exposure or args.horizon: parser.error("provide --network when using exposure or horizon data")
            args.demo = True
            print("No prepared local network found; opening the labelled artificial demo.", flush=True)
    horizon_frames = None
    if args.demo:
        path = ROOT / "examples/ab-interface-v1.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        graph = artificial_graph(data)
        exposure = load_snapshot(path, network_version=graph.network.version, segment_ids=[s.segment_id for s in graph.network.segments], timestamp=datetime.fromisoformat(data["exposure"]["timestamp"]))
    else:
        network = load_package(args.network)
        graph = DirectedMultiGraph(network, network.related_tables)
        exposure = None
        if args.horizon:
            from sunroute.horizon import HorizonPackage
            from sunroute.horizon_frames import HorizonFrames
            horizon_frames = HorizonFrames(HorizonPackage(args.horizon, network.version), network)
            exposure, _ = horizon_frames.frame(datetime.fromisoformat(args.timestamp or '2026-10-13T10:00:00+08:00'))
        if args.exposure:
            data = json.loads(args.exposure.read_text(encoding="utf-8"))
            instant = datetime.fromisoformat(data.get("exposure", data)["timestamp"])
            exposure = load_snapshot(args.exposure, network_version=network.version, segment_ids=[s.segment_id for s in network.segments], timestamp=instant)
    context = None
    context_path = args.map_context or (ROOT / "data/processed/map-context.json" if not args.demo else None)
    if context_path and context_path.is_file():
        candidate = json.loads(context_path.read_text(encoding="utf-8"))
        if args.map_context or candidate.get("network_version") == graph.network.version: context = candidate
    elif args.map_context:
        parser.error("map context file does not exist")
    shade_map = horizon_frames.frame(exposure.timestamp)[1] if horizon_frames else load_shade_map(args.shade_output, graph.network, exposure) if args.shade_output else None
    environment = None
    environment_path = args.environment_context or (ROOT / "data/processed/environment-context.json" if not args.demo else None)
    if environment_path and environment_path.is_file():
        environment = load_environment(environment_path, graph.network.version)
    elif args.environment_context:
        parser.error("environment context file does not exist")
    overrides = json.loads(args.building_access_overrides.read_text(encoding="utf-8")) if args.building_access_overrides else None
    application = Application(graph, exposure, artificial_geometry=args.demo, map_context=context, shade_map=shade_map, environment_context=environment, building_access_overrides=overrides, horizon_frames=horizon_frames)
    try:
        server = make_server(application, args.port)
    except OSError:
        if args.open_browser and args.port:
            url = f"http://127.0.0.1:{args.port}"
            try:
                with urlopen(url + "/api/network", timeout=2) as response:
                    current = json.load(response)
                if all(current.get(key) == application.map.get(key) for key in ("network_version", "exposure", "exposure_model", "artificial_geometry", "ui_version", "map_context_sha256", "shade_map", "environment", "building_access_policy")):
                    print(f"Matching map service is already running: {url}", flush=True)
                    open_map_browser(url)
                    return
            except (OSError, ValueError):
                pass
        raise
    url = f"http://127.0.0.1:{server.server_port}"
    print(f"Local route map: {url}", flush=True)
    if args.open_browser:
        open_map_browser(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
