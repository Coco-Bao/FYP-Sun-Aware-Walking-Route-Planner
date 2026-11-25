"""Build and benchmark a date-independent building horizon package."""
from pathlib import Path
import argparse
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor
import importlib.metadata
import json
import platform
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import numpy as np

from sunroute.horizon import (MODEL_VERSION, HorizonPackage, directions, load_top_height_index,
                              make_samples, sha256_file)
from sunroute.network.io import load_package
from sunroute.network.readers import fingerprint_database
from sunroute.shadow import solar_position
from sunroute.shelter import FIXED_COVER_POLICY


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--network", type=Path, required=True)
    parser.add_argument("--buildings", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--azimuth-step-deg", type=float, default=1.)
    parser.add_argument("--sample-spacing-m", type=float, default=5.)
    parser.add_argument("--receiver-offset-m", type=float, default=1.5)
    parser.add_argument("--cell-size-m", type=float, default=500.)
    parser.add_argument("--limit-segments", type=int, help="seeded spatially dispersed segment subset; omit for full network")
    parser.add_argument("--seed", type=int, default=20261125)
    parser.add_argument("--validation-samples", type=int, default=16)
    parser.add_argument("--progress-every", type=int, default=100)
    parser.add_argument("--workers", type=int, default=1, help="shared read-only geometry index; bounded worker threads")
    args = parser.parse_args(argv)
    try:
        vectors = directions(args.azimuth_step_deg)
        if args.limit_segments is not None and args.limit_segments <= 0:
            raise ValueError("limit segments must be positive")
        if args.validation_samples < 0 or args.progress_every <= 0 or args.workers <= 0:
            raise ValueError("invalid validation/progress settings")
        if args.output.exists():
            raise ValueError("output exists; choose a new directory")
        if any(p.name.lower().endswith('.gdb') for p in (args.output.resolve(), *args.output.resolve().parents)):
            raise ValueError("output must not be inside a FileGDB")
    except ValueError as e:
        parser.error(str(e))
    started = perf_counter()
    timings = {}
    network = load_package(args.network)
    samples, segments = make_samples(network, args.sample_spacing_m, args.receiver_offset_m)
    if args.limit_segments is not None and args.limit_segments < len(segments):
        ids = set(np.random.default_rng(args.seed).choice(len(segments), args.limit_segments, replace=False).tolist())
        selected, blocks, offset = [], [], 0
        for i, s in enumerate(segments):
            if i in ids:
                block = samples[s['start']:s['stop']]
                selected.append({**s, 'start': offset, 'stop': offset + len(block)})
                blocks.append(block)
                offset += len(block)
        samples, segments = np.concatenate(blocks), selected
    timings['network_and_samples_s'] = perf_counter() - started
    stamp = perf_counter()
    print('Fingerprinting and loading all building footprints...', flush=True)
    before = fingerprint_database(args.buildings)
    index = load_top_height_index(args.buildings, args.cell_size_m)
    if fingerprint_database(args.buildings) != before:
        raise ValueError('building database changed during loading')
    timings['building_fingerprint_load_index_s'] = perf_counter() - stamp
    args.output.mkdir(parents=True, exist_ok=False)
    np.save(args.output / 'samples.npy', samples, allow_pickle=False)
    (args.output / 'segments.json').write_text(json.dumps(segments, ensure_ascii=False, indent=2))
    profiles = np.lib.format.open_memmap(args.output / 'horizon.npy', mode='w+', dtype=np.float32,
                                        shape=(len(samples), len(vectors)))
    azimuths = np.arange(len(vectors)) * args.azimuth_step_deg
    active = np.ones(len(samples), dtype=bool)
    for s in segments:
        if s['fixed_cover_source']:
            active[s['start']:s['stop']] = False
    profiles[~active] = 90.
    active_ids = np.flatnonzero(active)
    per_sample = []
    stamp = perf_counter()
    print(json.dumps({'stage': 'profiles', 'samples': len(samples), 'active': len(active_ids),
                      'bins': len(vectors), **index.metadata}), flush=True)
    def compute_one(i):
        tick = perf_counter()
        row = index.profile(samples[i, :3], azimuths)
        return i, row, perf_counter() - tick
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        # Bounded queue prevents a long run from retaining all result rows.
        results = pool.map(compute_one, active_ids, buffersize=2 * args.workers)
        for done, (i, row, seconds) in enumerate(results, 1):
            profiles[i] = row
            per_sample.append(seconds)
            if done % args.progress_every == 0 or done == len(active_ids):
                elapsed = perf_counter() - stamp
                print(json.dumps({'done': done, 'total': len(active_ids), 'elapsed_s': round(elapsed, 3),
                                  'remaining_estimate_s': round(elapsed / done * (len(active_ids) - done), 1)}), flush=True)
    profiles.flush()
    timings['profiles_s'] = perf_counter() - stamp
    stamp = perf_counter()
    # Deliberately unpruned reference: independent of cell upper bounds.
    checked = np.random.default_rng(args.seed + 1).choice(active_ids, min(args.validation_samples, len(active_ids)), replace=False)
    rng = np.random.default_rng(args.seed + 2)
    max_pruning_error = 0.
    held_out_errors, disagreements = [], []
    for i in checked:
        bins = rng.choice(len(vectors), min(12, len(vectors)), replace=False)
        reference = index.reference_profile(samples[i, :3], azimuths[bins])
        max_pruning_error = max(max_pruning_error, float(np.max(np.abs(reference - profiles[i, bins]))))
        # Off-grid geometry and real seasonal sun directions, not input table directions.
        solar = [solar_position(datetime.fromisoformat(f'2026-{day}T{hour}:00:00+08:00'), 22.28325, 114.15825)
                 for day in ['06-21', '10-13', '12-21'] for hour in ['08', '10', '12', '14', '16', '17']]
        elevations, az = np.asarray(solar).T
        exact = index.reference_profile(samples[i, :3], az)
        nearest = np.floor((az % 360) / args.azimuth_step_deg + .5).astype(int) % len(vectors)
        approx = profiles[i, nearest]
        held_out_errors.extend(np.abs(exact - approx).tolist())
        disagreements.extend(((elevations > 0) & ((elevations > exact) != (elevations > approx))).tolist())
    timings['reference_validation_s'] = perf_counter() - stamp
    if max_pruning_error > 1e-4:
        raise ValueError(f'cell-pruned horizon disagrees with reference: {max_pruning_error}')
    validation = {'reference_sample_count': len(checked), 'reference_grid_directions_per_sample': min(12, len(vectors)),
                  'max_grid_error_deg_including_float32': max_pruning_error,
                  'off_grid_seasonal_queries': len(disagreements), 'off_grid_state_disagreements': int(sum(disagreements)),
                  'off_grid_abs_horizon_error_deg_p50_p95_max': np.quantile(held_out_errors, [.5, .95, 1]).tolist() if held_out_errors else None,
                  'meaning': 'agreement with unpruned TOP-FILLED geometry, not field accuracy or finite-base equivalence'}
    file_hashes = {name: sha256_file(args.output / name) for name in ['samples.npy', 'horizon.npy', 'segments.json']}
    manifest = {'model_version': MODEL_VERSION, 'complete': True, 'network_version': network.version,
                'implementation_sha256': {name: sha256_file(Path(__file__).resolve().parents[1] / name)
                                          for name in ['src/sunroute/horizon.py', 'scripts/compute_horizon.py']},
                'network_source_sha256': sha256_file(args.network / 'network.json'),
                'building_source_sha256': before, 'horizontal_crs': 'EPSG:2326',
                'network_vertical_crs': 'EPSG:5738', 'building_vertical_datum': 'not independently confirmed',
                'azimuth_step_deg': args.azimuth_step_deg, 'azimuth_origin_deg': 0,
                'azimuth_direction': 'clockwise_from_north', 'azimuth_query': 'nearest; half bins round up; circular wrap',
                'sample_spacing_max_3d_m': args.sample_spacing_m, 'receiver_offset_m': args.receiver_offset_m,
                'sample_columns': ['x', 'y', 'receiver_z_m', 'along_segment_m', 'represented_length_m'],
                'sample_count': len(samples), 'geometric_sample_count': len(active_ids), 'segment_count': len(segments),
                'full_network': len(segments) == len(network.segments), 'selection_seed': args.seed,
                'fixed_cover_policy': FIXED_COVER_POLICY, 'fixed_cover_storage': '90-degree constant rows',
                'missing_top_policy': 'ignore; BaseHeight not required', 'building_index': index.metadata,
                'limitations': ['filled undercrofts', 'no terrain, vegetation or clouds', 'nearest angular bin',
                                'spatial midpoint quadrature', 'no routing algorithm or availability changes'],
                'file_sha256': file_hashes}
    # Manifest written last; partial construction is never a valid package.
    (args.output / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False))
    stamp = perf_counter()
    package = HorizonPackage(args.output, network.version)
    timings['verify_and_load_package_s'] = perf_counter() - stamp
    query_times = []
    for k in range(100):
        tick = perf_counter()
        package.sunlit(30., k * 3.61)
        query_times.append(perf_counter() - tick)
    when = datetime.fromisoformat('2026-10-13T10:00:00+08:00')
    tick = perf_counter()
    exposures = package.exposure_at(when)
    snapshot_seconds = perf_counter() - tick
    traversal_times = []
    for s in segments:
        if s['fixed_cover_source']:
            continue
        tick = perf_counter()
        package.traversal_exposure(s['segment_id'], when)
        traversal_times.append(perf_counter() - tick)
        if len(traversal_times) == 200:
            break
    timings['total_s'] = perf_counter() - started
    diagnostics = {'timings': timings, 'validation': validation,
                   'profile_seconds_p50_p95_max': np.quantile(per_sample, [.5, .95, 1]).tolist() if per_sample else [],
                   'query_all_samples_warm_seconds_p50_p95': np.quantile(query_times, [.5, .95]).tolist(),
                   'snapshot_all_segments_seconds': snapshot_seconds,
                   'traversal_seconds_p50_p95': np.quantile(traversal_times, [.5, .95]).tolist() if traversal_times else [],
                   'snapshot_total_sunlit_m': sum(exposures.values()),
                   'horizon_file_bytes': (args.output / 'horizon.npy').stat().st_size,
                   'runtime': {'python': platform.python_version(), 'platform': platform.platform(),
                               **{p: importlib.metadata.version(p) for p in ['numpy', 'shapely', 'pyogrio', 'pyproj']}},
                   'arguments': {k: str(v) if isinstance(v, Path) else v for k, v in vars(args).items()}}
    (args.output / 'diagnostics.json').write_text(json.dumps(diagnostics, indent=2, allow_nan=False))
    print(json.dumps(diagnostics, indent=2), flush=True)


if __name__ == '__main__':
    main()
