# FYP-Sun-Aware-Walking-Route-Planner-for-High-Density-Urban-Environments
Sun-Aware Walking Route Planner for High-Density Urban Environments: A Hong Kong Case Study

## Project documents

- [A-part code plan and live progress checklist](docs/a-part-design.md) (中文)
- [A/B interface v1.0 — share with partner](docs/ab-interface-v1.md) (中文)
- [Data suitability and candidate study area](docs/data-assessment.md) (中文)
- [Shared repository workflow](docs/collaboration.md) (中文)
- [Batch 1: reproducible network preparation](docs/network-preparation.md) (中文)

Raw GIS data, local assessment utilities, generated audit outputs, browser
previews, environments, and caches are excluded from this repository. The
portable data conclusions above contain the findings relevant to development.

## First implementation scope

The core spatial inputs are the 3D Pedestrian Network and Building FileGDBs.
The local BIT00 file is an optional model-download index, not a required runtime
input for footprint-and-height shadow approximations. Neither main dataset is
split into downloadable study-area tiles, so the candidate boundary remains
independent of the BIT00 sheet grid.

Start with manual origin/destination and date/time selection, shortest and
sun-aware routes, route maps, distance and sun-exposure comparisons. Use a
distance objective initially; elevator waiting and detailed travel-time models
are deferred. Retain direction, enabled status, and applicable access-hour rules.
Static route guidance can precede live positioning and rerouting. Accurate
multi-level connections and height/shade validation remain required.

## A-part design and shared A/B contract

- [Artificial exchange fixture](examples/ab-interface-v1.json)
- [Shared contract types](src/sunroute/contracts.py) and [default/weighted cost adapter](src/sunroute/costs.py)

The interface skeleton requires Python 3.10 or newer and only the standard
library; no GIS packages or source datasets are needed. From the repository
root, test without B:

```powershell
python scripts/demo_ab_interface.py
python -m unittest discover -s tests -p "test_*.py" -v
```

Development cost defaults to segment length when exposure is unavailable, with
an explicit fallback marker. Evaluation mode rejects missing or mock exposure.
The demo compares two predefined candidates. Draft network preparation is now
implemented; topology validation and route search follow in later batches.

## Prepare a draft network from local GIS data

The pinned GIS dependencies require Python 3.12+ (tested locally on 3.13).
Contract-only development remains compatible with Python 3.10+.

```powershell
python -m pip install -r requirements-network.txt
python scripts/prepare_network.py --data-root .. --output data/processed/batch-1
```

`--data-root` contains `3D_Pedestrian_Network_FGDB`. The candidate area is
configured in `config/study-area.json`. Outputs preserve source parts and use
exact 3D endpoint connections, with stable versions, directed edges, source
attributes, related access tables, provenance, and checksums. The output
directory must be new and is excluded from Git.

This is explicitly an unvalidated draft: interior junction splitting, tolerance
repairs, access-hour evaluation, and path search are not yet implemented. The
shared contract and cost demo continue to run independently of B and GIS data.

## Development progress

The first version is planned in six batches; batch 1 is complete. The earlier
shared contract/default-cost work is batch 0. Next: topology and access rules,
shortest-path routing, exposure integration and metrics, API/map demonstration,
and experiments/performance evaluation. Real B integration is tracked separately
from mocked testing. See the [code checklist](docs/a-part-design.md) for completed,
partial, and pending modules; update it with each batch.
