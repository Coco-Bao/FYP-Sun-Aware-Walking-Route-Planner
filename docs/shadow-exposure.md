# B module: route-height direct-sun exposure

Canonical implementation: `src/sunroute/shadow.py`; CLI: `scripts/compute_exposure.py`;
checks: `scripts/check_shadow_output.py`; tests: `tests/test_shadow*.py`.
This is a development geometry model under the existing A/B v1 contract.

## Environment and inputs

Python 3.12+ with `requirements-shadow.txt`. Recorded test environment: Python
3.14.0, GeoPandas 1.1.4, Pyogrio 0.13.0, PyProj 3.8.0, Shapely 2.1.2, NumPy 2.5.3.
This is an alternative complete GIS environment to `requirements-network.txt`;
do not install the conflicting pins together. Fresh installs on other operating
systems have not been tested.

Inputs are a complete versioned network directory, Building FileGDB and a
timezone-aware daytime instant. Required Building fields: BuildingID, BaseHeight,
TopHeight, BuildingBlockType, Status. XY is EPSG:2326; road Z is EPSG:5738/HKPD.
The study core is read from the loaded network's settings.bbox_wgs84, not a mutable
checkout config. Building vertical datum compatibility remains unverified.

From the repository root:

```sh
python scripts/compute_exposure.py \
  --network data/processed/network-2026-10-16 \
  --buildings ../Building_Outline.gdb \
  --timestamp 2026-10-13T10:00:00+08:00 \
  --sample-spacing-m 5 \
  --receiver-offset-m 1.5 \
  --missing-height-policy zero \
  --output data/processed/exposure-new-run

python scripts/check_shadow_output.py \
  --network data/processed/network-2026-10-16 \
  --output data/processed/exposure-new-run
```

Output directories must be new. The outer workspace's old script is only a
compatibility wrapper; this repository runs without it.

`--missing-height-policy zero` is the default. A building whose BaseHeight or
TopHeight is missing or invalid is treated as having zero relative height and
does not cast a shadow; its absolute TopHeight is never filled with the number
zero. The summary records how many polygon parts were ignored, and this policy
has its own model/exposure version. Use `--missing-height-policy uncertain` to
reproduce the original treatment and compare its exposure and routing results.

## Algorithm

1. Calculate approximate solar elevation/azimuth at the core centre using the
   [NOAA equations](https://gml.noaa.gov/grad/solcalc/solareqns.PDF).
   Azimuth is clockwise from north.
2. Approximate buildings by opaque, solid footprint prisms spanning BaseHeight
   to TopHeight. No vertical datum transformation is applied.
3. Extend actual network XY bounds toward the sun. A height-based cap uses the
   maximum known territory-wide top and lowest receiver height. Read intersecting
   buildings, repair invalid geometry and index known/unknown-height parts separately.
4. Divide each segment into ceil(length/spacing) equal 3D arc-length intervals.
   Sample their midpoints at road Z plus the receiver offset.
5. Ray height at horizontal distance d is receiver_z+d*tan(elevation). Positive
   overlap of footprint crossing and building-height intervals means shaded.
6. Under the default zero policy, missing-height buildings cast no shadow.
   Under the uncertain policy, a ray intersecting one without known obstruction
   gives uncertain; otherwise sunlit. A known obstruction establishes shade.
7. With no uncertain intervals, return n_sunlit/n. Otherwise export missing/null.
   CSV bounds are n_sunlit/n and (n_sunlit+n_uncertain)/n.

Equal 3D interval lengths make count ratios approximate length ratios. α is not
an input. Before ray tests, `Location=2` gives fixed cover (`indoor`); otherwise
`FeatureType=2` with `WeatherProof=1` gives fixed cover (`covered_footbridge`).
Synthetic endpoint connectors do not inherit a cover assertion. These segments
skip ray tests, emit shaded samples and `confirmed_covered` with sun_fraction=0.
Other segments retain geometric classification. No network topology or cost
formula is changed. `segments.csv` records `fixed_cover_source`, and summary.json
records the policy and counts. New outputs use a distinct v2 model version.

`/api/network` exposes `fixed_cover_source` on each segment. `/api/shade` exposes
segment_id and fixed_cover_source on each piece; legacy outputs without the
policy still load using their original computed/missing semantics. The map draws
fixed cover in purple, geometric shade in blue, and direct sun in orange. Covered
footbridges retain their rail outlines with a purple centre. Fixed cover never
enters the blue shade drawing path.

Current local pilot output: `data/processed/exposure-fixed-cover-2026-11-24`.
Start with `--exposure` pointing to its exposure_snapshot.development.json and
`--shade-output` pointing to that same directory. Old snapshots remain separate.

### Baseline demo service

The active test baseline is 2026-10-13 at 10:00 Hong Kong time. The extra
12:00, 14:00 and 17:00 demo snapshots and their dedicated loading/selection
code were retired on 2026-11-25 ahead of the full-day time-varying study.

```sh
../my_ds_env/bin/python scripts/serve.py \
  --network data/processed/network-2026-10-16 \
  --exposure data/processed/exposure-fixed-cover-2026-11-24/exposure_snapshot.development.json \
  --shade-output data/processed/exposure-fixed-cover-2026-11-24 \
  --map-context data/processed/map-context.json \
  --environment-context data/processed/environment-context.json \
  --open-browser
```

`/api/shade` returns the configured baseline shade map. Route/compare requests
must match the loaded snapshot's instant; other times are rejected rather than
silently reusing baseline exposure. The frontend retains its free date/time
input. Changing away from the loaded instant clears old route results and hides
baseline shade; returning to the baseline restores the loaded shade map.
No discrete demo-time selector, multi-frame catalogue, or additional snapshot
CLI arguments remain. Full-day storage and lookup will be implemented as a
separate research feature.

## Outputs and dictionary

| File | Purpose |
|---|---|
| exposure_snapshot.development.json | A/B v1 metadata and segment_id-keyed records |
| samples.csv | Midpoints, road/receiver heights and sunlit/shaded/uncertain |
| segments.csv | Segment lengths, height statistics, counts and fraction bounds |
| summary.json | Versions, source fingerprints, time, solar angles, caster region, limitations |
| route_heights.svg | Core-area source route Z illustration |
| route_direct_sun.svg | Core-area sample classification illustration |
| execution.json | Python/dependencies, source fingerprint, phase timings and hashes of the six outputs |

| Sample column | Meaning |
|---|---|
| segment_id / sample_index | Physical identity / zero-based interval number |
| x / y | EPSG:2326 easting/northing, metres |
| route_z_m / receiver_z_m | Road elevation / road Z plus offset, metres |
| direct_sun_status | sunlit / shaded / uncertain |

| Segment column | Meaning |
|---|---|
| segment_id / source_route_id | Physical identity / original government record |
| length_3d_m | 3D arc length |
| route_z_min_m / route_z_max_m / route_z_mean_m | Source elevation statistics; mean weighted by leg length |
| shelter_class | Retained network attribute, not applied as a shelter override |
| samples_sunlit / samples_shaded / samples_uncertain | Interval counts |
| sun_fraction | Available ratio; empty CSV field when uncertain |
| sun_fraction_lower / sun_fraction_upper | Uncertainty bounds, not statistical confidence intervals |
| fixed_cover_source | indoor / covered_footbridge; empty for geometrically classified segments |

The snapshot uses the strict contract in docs/ab-interface-v1.md. Under the zero
policy the assumption is recorded in summary.json; any remaining missing exposure
still has a null fraction. The checker validates hashes, identities, sample locations and exposure
agreement; it does not provide independent accuracy evidence.

## Validation and limits

```sh
python -m unittest discover -s tests -p 'test_shadow*.py' -v
python -m unittest discover -s tests -p 'test_*.py'
node --test tests/test_place_labels.js
```

HTTP tests need temporary localhost socket permission. Model limitations include
unconfirmed height datum/fixed cover, missing heights, solid prisms, omitted
trees/terrain/small shelters/clouds, sampling sensitivity and absent field checks.
Nighttime is rejected. Degenerate all-collinear XY network bounds are not covered
by current region-construction validation. Unknown buildings taller than the
largest known top can fall outside the heuristic search cap.

Use --exposure and --shade-output in serve.py for map integration. Grey building
context is display geometry, not the whole caster set. See SUBMISSION.md.
Computed means model output, not field accuracy, UV dose or health benefit.
