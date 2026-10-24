# FYP-Sun-Aware-Walking-Route-Planner-for-High-Density-Urban-Environments
Sun-Aware Walking Route Planner for High-Density Urban Environments: A Hong Kong Case Study

## Current B handoff (2026-10-17)

The route-height shadow implementation is now in this repository:
`src/sunroute/shadow.py`, `scripts/compute_exposure.py` and `scripts/check_shadow_output.py`.
See [submission runbook](SUBMISSION.md), [B algorithm](docs/shadow-exposure.md),
[acceptance status](docs/b-delivery-status.md) and [data inventory](data/README.md).
The real pilot snapshot is integrated and reproducible. Height datum, fixed-cover
confirmation, sampling sensitivity and field checks remain incomplete.
Earlier batch notes below describe historical acceptance, not current B integration status.

## Project documents

For the merged A/B browser demo, double-click `start_integrated_demo.cmd` after
preparing the matching local snapshot. See [integrated preview](docs/integrated-preview.md)
for regeneration, fixed-time examples and current validation limits.

- [A-part code plan and live progress checklist](docs/a-part-design.md) (中文)
- [A/B interface v1.0 — share with partner](docs/ab-interface-v1.md) (中文)
- [Data suitability and candidate study area](docs/data-assessment.md) (中文)
- [Shared repository workflow](docs/collaboration.md) (中文)
- [Batch 1: reproducible network preparation](docs/network-preparation.md) (中文)
- [Batch 2: 3D topology, access rules and multigraph](docs/topology-and-access.md) (中文)
- [Batch 3: Dijkstra, fixed-node OD and route CLI](docs/shortest-routing.md) (中文)
- [Batch 4: exposure snapshots and paired route metrics](docs/exposure-comparison.md) (中文)
- [Batch 5: local HTTP API and offline walking-network map](docs/api-map.md) (中文)
- [Batch 6: reproducible experiments and performance](docs/experiments.md) (中文)
- [First version: runbook and remaining acceptance](docs/first-version.md) (中文)
- [Place search and zoom-dependent map labels](docs/place-search-map.md) (中文)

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
The demo compares two predefined candidates. Network preparation, endpoint
junction splitting, access snapshots and a directed multigraph are implemented.
Dijkstra and fixed-node snapshot routing are implemented; field validation
remains pending. Exposure loading and paired comparison metrics are implemented.
A real B development snapshot is integrated; shade accuracy validation remains pending.

## Prepare a network from local GIS data

The pinned GIS dependencies require Python 3.12+ (tested locally on 3.13).
Contract-only development remains compatible with Python 3.10+.

```powershell
python -m pip install -r requirements-network.txt
python scripts/prepare_network.py --data-root .. --output data/processed/batch-2 --check-time 2026-10-13T12:00:00+08:00
python scripts/check_network.py --network data/processed/batch-2
```

`--data-root` contains `3D_Pedestrian_Network_FGDB`. The candidate area is
configured in `config/study-area.json`. Outputs preserve 3D geometry and split
endpoint junctions, with stable versions, directed edges, source attributes,
access tables, provenance and checksums. Positive numerical gaps up to 1 mm use
explicit connectors; larger gaps require reviewed evidence. The output directory
must be new and is excluded from Git. Use `--source-parts` to reproduce batch 1.

Structural checks and source-model reachability tests do not establish field
validity. Access snapshots exclude unknown rules by default; holiday rules need
an explicit calendar. See the batch 2 document for policies and pending checks.
The shared contract and cost demo run independently of B and GIS data.

## Development progress

The six planned batches have passed A-side software
acceptance, with field checks tracked separately. The earlier shared contract/
default-cost work is batch 0. Real B development integration is available;
field checks and formal exposure-benefit experiments remain incomplete and are
tracked separately from mocked testing. See the [code checklist](docs/a-part-design.md) for completed,
partial, and pending modules; update it with each batch.

Run real-network shortest-route regression with an independent distance check:

```powershell
python scripts/demo_routes.py --network data/processed/batch-2 --verify-reference
```

For individual node queries, see the batch 3 document. Route output stays in
EPSG:2326 XY / EPSG:5738 Z. Missing exposure metrics remain null; development
fallback routing must not be presented as measured sun avoidance.

Try paired search with explicitly artificial exposure:

```powershell
python scripts/demo_exposure_routes.py
```

Use `scripts/route.py --exposure snapshot.json --compare` with a network and fixed
node query to integrate B. See batch 4 for strict snapshot fields, coverage rules,
complete/partial metrics and evaluation restrictions.

On Windows, **double-click `start_map.cmd` in the repository root**. It starts the
API and opens Chrome, using the local `data/processed/batch-2` network when
available, otherwise the labelled artificial demo. Keep the server window open.
Do not open `index.html` directly: the page needs the local routing API.

Start the local map and API without GIS data:

```powershell
python scripts/serve.py --demo
```

Open `http://127.0.0.1:8765`. For the real network use
`python scripts/serve.py --network data/processed/batch-2`, optionally adding
`--exposure snapshot.json`. The offline map retains projected coordinates and
offers Chinese/English place search and zoom-dependent place labels. Type IFC
and Hong Kong Station; the UI keeps names while the server resolves source-related
3D access nodes. See the place search document for optional local building
outlines, HTTP extensions and acceptance limits.

Run an independent deterministic OD sample with an alpha sweep:

```powershell
python scripts/run_route_experiments.py --network data/processed/batch-2 --timestamp 2026-10-13T12:00:00+08:00 --sample-count 24 --seed 2601 --alphas 0 1 2 5 --repeats 3 --output data/processed/experiment-default
```

Use `--plan` to replay saved OD, and `--exposure` to integrate B. Experiments keep
failed, unchanged and incomplete queries; mock and computed metrics stay separate.
Output directories are new and local. See batch 6 for timing protocol and source
fingerprints. A* remains an optional future optimization.
