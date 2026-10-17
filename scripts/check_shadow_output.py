"""Validate a B output directory against its exact A network package."""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from sunroute.contracts import ContractError
from sunroute.exposure_io import load_snapshot
from sunroute.network.io import load_package
from sunroute.shade_map import load_shade_map


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--network", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="existing B output directory")
    args = parser.parse_args(argv)
    network = load_package(args.network)
    summary = json.loads((args.output / "summary.json").read_text(encoding="utf-8"))
    exposure = load_snapshot(args.output / "exposure_snapshot.development.json",
                             network_version=network.version,
                             segment_ids=[s.segment_id for s in network.segments],
                             timestamp=datetime.fromisoformat(summary["timestamp"]))
    shade = load_shade_map(args.output, network, exposure)
    execution_path = args.output / "execution.json"
    if execution_path.is_file():
        execution = json.loads(execution_path.read_text(encoding="utf-8"))
        expected = {"summary.json", "samples.csv", "segments.csv", "exposure_snapshot.development.json",
                    "route_heights.svg", "route_direct_sun.svg"}
        if set(execution["file_sha256"]) != expected:
            raise ContractError("execution manifest must cover exactly the six B output files")
        for name, digest in execution["file_sha256"].items():
            if hashlib.sha256((args.output / name).read_bytes()).hexdigest() != digest:
                raise ContractError(f"shadow output checksum mismatch: {name}")
    result = dict(status="ok", network_version=network.version, exposure_version=exposure.exposure_version,
                  timestamp=exposure.timestamp.isoformat(), coverage=exposure.coverage(),
                  samples=shade["counts"], execution_manifest_checked=execution_path.is_file(),
                  field_validated=False)
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
