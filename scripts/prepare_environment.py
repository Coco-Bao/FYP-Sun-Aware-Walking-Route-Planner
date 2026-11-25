"""Export official water, shoreline and selected site polygons for the web map."""
import argparse
import json
from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from sunroute.environment import prepare_environment
from sunroute.network.io import load_package


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--network", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True, help="regional iB1000 GeoPackage")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists(): parser.error("choose a new output file")
    result = prepare_environment(load_package(args.network), args.source)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    print(json.dumps(dict(features=len(result["features"]), counts=dict(Counter(f["kind"] for f in result["features"])))))


if __name__ == "__main__": main()
