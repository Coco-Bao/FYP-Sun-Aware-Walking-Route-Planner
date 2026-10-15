"""Query an existing network package using fixed node IDs; emit UTF-8 JSON."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import sys

from .contracts import ContractError, ExposureUnavailable
from .exposure_io import load_snapshot
from .network.graph import DirectedMultiGraph
from .network.io import load_package
from .routing.service import RoutingRequest, RoutingService


def main(argv=None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments and arguments[0] == "experiment":
        from .experiment_cli import main as experiment_main
        return experiment_main(arguments[1:])
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--network", type=Path, required=True)
    parser.add_argument("--origin", required=True, help="persistent node_id in this package")
    parser.add_argument("--destination", required=True)
    parser.add_argument("--timestamp", required=True, help="timezone-aware ISO 8601 instant")
    parser.add_argument("--network-version", help="expected network_version; defaults to loaded version")
    parser.add_argument("--objective", choices=["shortest", "sun_aware"], default="shortest")
    parser.add_argument("--alpha", type=float, default=1.0)
    parser.add_argument("--mode", choices=["development", "evaluation"], default="development")
    parser.add_argument("--unknown-policy", choices=["exclude", "error", "allow"], default="exclude")
    parser.add_argument("--exposure", type=Path, help="v1 JSON snapshot at the requested instant")
    parser.add_argument("--compare", action="store_true", help="compare shortest and sun-aware at the same OD/snapshot")
    args = parser.parse_args(arguments)
    try:
        network = load_package(args.network)
        request = RoutingRequest(args.network_version or network.version, args.origin, args.destination,
                                 datetime.fromisoformat(args.timestamp), args.objective, args.alpha, args.mode, args.unknown_policy)
        exposure = load_snapshot(args.exposure, network_version=network.version,
                                 segment_ids=[s.segment_id for s in network.segments], timestamp=request.timestamp,
                                 mode=request.mode) if args.exposure else None
        service = RoutingService(DirectedMultiGraph(network, network.related_tables), exposure_provider=exposure)
        result = service.compare(request) if args.compare else service.route(request)
        print(json.dumps(result.to_dict(), ensure_ascii=False, allow_nan=False))
        return 0 if result.status == "ok" else 1
    except ExposureUnavailable as error:
        print(json.dumps({"status": "exposure_unavailable", "message": str(error)}, ensure_ascii=False))
        return 1
    except (ContractError, OSError, ValueError) as error:
        print(json.dumps({"status": "invalid_input", "message": str(error)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
