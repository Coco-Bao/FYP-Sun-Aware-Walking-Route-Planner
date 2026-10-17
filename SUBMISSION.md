# Submission and handoff

This is a portable source deliverable for a development prototype. Start with
README.md, docs/shadow-exposure.md and docs/b-delivery-status.md. Remaining
research validation is explicitly listed; directory cleanup does not close it.

## Code-only check

Python 3.10+ is sufficient for contract/routing demos:

```sh
python scripts/demo_ab_interface.py
python scripts/demo_exposure_routes.py
```

For B and GIS, use Python 3.12+ (recorded tests: 3.14.0):

```sh
python -m venv .venv
# Activate .venv using the command for your operating system, then:
python -m pip install -r requirements-shadow.txt
python -m unittest discover -s tests -p 'test_*.py'
```

Optional Node test: `node --test tests/test_place_labels.js`.
Source ZIP excludes environments, raw GIS, personal notes, historical models,
Git metadata, caches and generated pilot data.

## Replay real data

Unpack the separate pilot-data ZIP at repository root. Raw GIS is unnecessary
to replay this snapshot. Paths follow data/README.md.

```sh
python scripts/check_shadow_output.py \
  --network data/processed/network-2026-10-16 \
  --output data/processed/exposure-reproduced-2026-10-17

python scripts/serve.py \
  --network data/processed/network-2026-10-16 \
  --exposure data/processed/exposure-reproduced-2026-10-17/exposure_snapshot.development.json \
  --shade-output data/processed/exposure-reproduced-2026-10-17 \
  --map-context data/processed/map-context.json
```

Open http://127.0.0.1:8765/, use 2026-10-13 10:00 Hong Kong time and development
mode. Example: 利基商業大廈 → 中環街市, α=5. The partial snapshot cannot meet
evaluation mode's all-network requirement. These are model outputs, not field validation.

To regenerate B, obtain Building data and follow docs/shadow-exposure.md. Use a
new output directory; old results are preserved.

## Git handoff

The code archive is an integrated working-tree snapshot, including pre-existing
map changes. It is not a commit or push. Review git diff and file ownership in
docs/b-delivery-status.md before module-sized commits. Keep raw GIS, processed
data and ZIP deliverables out of Git.
