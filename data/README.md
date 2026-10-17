# Local GIS inputs and generated data

Raw FileGDBs and data/processed are excluded from Git. The source ZIP contains
this inventory. A separate optional pilot-data ZIP restores processed data.

## Official sources

- [Lands Department Building dataset](https://portal.csdi.gov.hk/csdi-webpage/dataset/landsd_rcd_1637211194312_35158): Building FileGDB with footprint and BaseHeight/TopHeight.
- [Lands Department 3D Pedestrian Network](https://data.gov.hk/en-data/dataset/hk-landsd-openmap-3d-pedestrian-network): FGDB distribution; local folder 3DPN_P2.gdb.

Catalogue pages checked on 2026-10-17. Original download dates, release IDs and
redistribution terms for the current copies have not been recovered. Do not use
file modification dates as download dates. Verify dataset conditions before
publishing data. New downloads may differ; rebuild network and exposure together.

## Input fingerprints

| Input | Required content | Current fingerprint |
|---|---|---|
| 3DPN_P2.gdb | PedestrianRoute and related tables | 570924e0a08f16793eb32d2af3255456ee4728e7f6c4444ccce66000dc4eb5dd |
| Building_Outline.gdb | Building polygons and heights | 6bb672827892923aea456ae36eb2d4d7760e9243d2c960abcf19616a48c35f24 |

These use fingerprint_database() over sorted .gdbtable/.gdbtablx files, not ZIP hashes.

## Optional pilot-data layout

```text
data/processed/
├── network-2026-10-16/
│   ├── manifest.json
│   ├── network.json
│   ├── source_attributes.json
│   ├── provenance.json
│   ├── related_tables.json
│   └── topology.json
├── exposure-reproduced-2026-10-17/
│   ├── exposure_snapshot.development.json
│   ├── summary.json
│   ├── samples.csv
│   ├── segments.csv
│   ├── route_heights.svg
│   ├── route_direct_sun.svg
│   └── execution.json
└── map-context.json
```

Core WGS84 bbox: [114.154,22.2795,114.1625,22.287]; routing buffer 250m.
Intersecting source lines are preserved in full with Z. Building caster selection
uses actual network bounds plus solar-direction extension. Display background
uses a separate 50m buffer. See docs/network-preparation.md and docs/shadow-exposure.md.
