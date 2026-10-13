"""Deterministic identifiers: no Python hash(), random UUIDs, or row-order IDs."""
from __future__ import annotations

import hashlib
import json

PIPELINE_VERSION = "source-parts-exact-endpoints-v1"
TOPOLOGY_PIPELINE_VERSION = "endpoint-junctions-explicit-links-v1"


def canonical_json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def network_version(settings: dict, source_sha256: str, features: list[dict]) -> str:
    return "net-" + digest({"pipeline": PIPELINE_VERSION, "settings": settings,
                            "source_sha256": source_sha256, "features": features})


def segment_id(route_id: int, part_index: int, points) -> str:
    return f"seg-{route_id}-{part_index}-{digest(points)[:16]}"


def node_id(point) -> str:
    return "node-" + digest(point)


def edge_id(segment: str, reversed: bool) -> str:
    return f"{segment}-{'r' if reversed else 'f'}"
