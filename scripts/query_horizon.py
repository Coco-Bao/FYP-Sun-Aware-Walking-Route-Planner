"""Query a horizon package without changing the existing demo server."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from sunroute.horizon import HorizonPackage
from sunroute.network.io import load_package
from sunroute.shadow import solar_position


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package', type=Path, required=True)
    parser.add_argument('--network', type=Path, required=True)
    parser.add_argument('--timestamp', required=True, help='timezone-aware ISO timestamp')
    parser.add_argument('--segment-id', help='also evaluate walking through this segment')
    parser.add_argument('--reversed', action='store_true')
    parser.add_argument('--speed-m-per-min', type=float, default=75.)
    parser.add_argument('--output', type=Path, help='optional new JSON file including all segment exposures')
    args = parser.parse_args(argv)
    when = datetime.fromisoformat(args.timestamp)
    network = load_package(args.network)
    package = HorizonPackage(args.package, network.version)
    elevation, azimuth = solar_position(when, 22.28325, 114.15825)
    exposures = package.exposure_at(when)
    result = {'timestamp': when.isoformat(), 'model_version': package.manifest['model_version'],
              'full_network': package.manifest['full_network'], 'segments': len(exposures),
              'solar_elevation_deg': elevation, 'solar_azimuth_deg': azimuth,
              'total_physical_length_m': sum(s['length_m'] for s in package.segments),
              'total_sunlit_length_m': sum(exposures.values()),
              'meaning': 'physical segment exposure; does not evaluate access rules or compute a route'}
    if args.segment_id:
        s = package.by_segment[args.segment_id]
        result['segment'] = {'segment_id': args.segment_id, 'length_m': s['length_m'],
                             'fixed_cover_source': s['fixed_cover_source'],
                             'snapshot_sunlit_length_m': exposures[args.segment_id],
                             'traversal_sunlit_length_m': package.traversal_exposure(
                                 args.segment_id, when, reversed=args.reversed,
                                 speed_m_per_min=args.speed_m_per_min),
                             'reversed': args.reversed, 'speed_m_per_min': args.speed_m_per_min}
    if args.output:
        with args.output.open('x', encoding='utf-8') as f:
            json.dump({**result, 'segment_sunlit_length_m': exposures}, f, ensure_ascii=False, indent=2, allow_nan=False)
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
