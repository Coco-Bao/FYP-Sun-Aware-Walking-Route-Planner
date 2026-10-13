"""First batch: preserve and export source parts with a conservative draft topology."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from sunroute.config import PrepareConfig
from sunroute.contracts import ContractError
from sunroute.network.io import write_package
from sunroute.network.normalize import normalize
from sunroute.network.readers import read_source


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "config/study-area.json")
    parser.add_argument("--data-root", type=Path, required=True, help="parent containing 3D_Pedestrian_Network_FGDB")
    parser.add_argument("--output", type=Path, required=True, help="new directory; existing outputs are never overwritten")
    args = parser.parse_args(argv)
    try:
        config = PrepareConfig.load(args.config)
        if args.output.resolve().exists() or any(p.name.lower().endswith(".gdb") for p in [args.output.resolve(), *args.output.resolve().parents]):
            raise ContractError("output must be a new directory outside any FileGDB")
        print("Reading source routes and related tables...", file=sys.stderr)
        source = read_source(config, args.data_root)
        prepared = normalize(source.features, settings=config.settings(), source_sha256=source.source_sha256)
        manifest = write_package(prepared, source, args.output)
    except (ContractError, OSError) as error:
        print(f"Preparation failed: {error}", file=sys.stderr)
        return 2
    print(json.dumps({"network_version": prepared.version, "counts": manifest["counts"],
                      "issue_counts": manifest["issue_counts"], "output": str(args.output.resolve()),
                      "topology_validated": False}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
