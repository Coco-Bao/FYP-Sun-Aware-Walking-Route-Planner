"""Normalize source parts without flattening Z, connecting parts, or snapping nodes."""
from __future__ import annotations

from dataclasses import dataclass, field
import math

from ..contracts import ContractError, Edge, Point3D, Segment
from . import identifiers


@dataclass(frozen=True)
class SourceFeature:
    route_id: int
    parts: tuple[tuple[Point3D, ...], ...]
    attributes: dict
    source_fid: int | None = None


@dataclass
class PreparedNetwork:
    version: str
    segments: list[Segment]
    edges: list[Edge]
    nodes: dict[str, Point3D]
    source_attributes: dict[str, dict]
    provenance: dict[str, dict]
    issues: list[dict]
    settings: dict
    source_sha256: str
    pipeline_version: str = identifiers.PIPELINE_VERSION
    preparation_stage: str = "source_parts_exact_endpoints_draft"
    topology_report: dict | None = None
    related_tables: dict = field(default_factory=dict)


def _code(attributes: dict, name: str, allowed: set[int]) -> int:
    value = attributes.get(name)
    if isinstance(value, bool) or not isinstance(value, int) or value not in allowed:
        raise ContractError(f"{name} requires a known integer code, got {value!r}")
    return value


def normalize(features: list[SourceFeature], *, settings: dict, source_sha256: str) -> PreparedNetwork:
    if not features:
        raise ContractError("no source routes intersect the study area")
    ids = set()
    clean = []
    issues = []
    for feature in features:
        if isinstance(feature.route_id, bool) or not isinstance(feature.route_id, int) or feature.route_id <= 0:
            raise ContractError("source route IDs must be positive integers")
        if feature.route_id in ids:
            raise ContractError(f"duplicate source route ID: {feature.route_id}")
        ids.add(feature.route_id)
        if feature.attributes.get("PedestrianRouteID") != feature.route_id:
            raise ContractError("source route ID disagrees with original attributes")
        try:
            _code(feature.attributes, "Direction", {-1, 0, 1})
            _code(feature.attributes, "Enabled", {1, 2})
        except ContractError as error:
            raise ContractError(f"route {feature.route_id}: {error}") from error
        if not feature.parts:
            raise ContractError(f"route {feature.route_id}: geometry has no parts")
        parts = []
        for part in feature.parts:
            if len(part) < 2:
                raise ContractError(f"route {feature.route_id}: part has fewer than two points")
            points = []
            for point in part:
                if len(point) != 3 or any(isinstance(v, bool) or not isinstance(v, (float, int)) or not math.isfinite(v) for v in point):
                    raise ContractError(f"route {feature.route_id}: geometry requires finite XYZ points")
                points.append(tuple(0.0 if v == 0 else float(v) for v in point))
            if sum(math.dist(a, b) for a, b in zip(points, points[1:])) <= 0:
                raise ContractError(f"route {feature.route_id}: part has zero 3D length")
            parts.append(tuple(points))
        clean.append(SourceFeature(feature.route_id, tuple(parts), feature.attributes, feature.source_fid))
    clean.sort(key=lambda feature: feature.route_id)
    signatures = [{"route_id": f.route_id, "parts": f.parts, "attributes": f.attributes,
                   "source_fid": f.source_fid} for f in clean]
    version = identifiers.network_version(settings, source_sha256, signatures)
    result = PreparedNetwork(version, [], [], {}, {}, {}, issues, settings, source_sha256)
    for feature in clean:
        attributes = feature.attributes
        result.source_attributes[str(feature.route_id)] = {**attributes, "source_fid": feature.source_fid}
        def issue(code: str):
            issues.append({"source_route_id": feature.route_id, "code": code})
        if attributes["Enabled"] == 2:
            issue("disabled_route_excluded")
            continue
        cover = attributes.get("WeatherProof")
        shelter = {1: "candidate_covered", 2: "uncovered", 3: "unknown"}.get(cover, "unknown")
        if cover not in {1, 2, 3} or isinstance(cover, bool):
            shelter = "unknown"
            issue("unknown_weatherproof_code")
        if attributes.get("Location") not in {1, 2} or isinstance(attributes.get("Location"), bool):
            issue("unknown_location_code")
        gradient = attributes.get("Gradient")
        if gradient is not None and (not isinstance(gradient, (float, int)) or isinstance(gradient, bool) or not math.isfinite(gradient) or gradient < 0 or gradient > math.pi / 2):
            issue("gradient_needs_verification")
        if len(feature.parts) > 1:
            issue("multipart_preserved_as_independent_parts")
        for part_index, points in enumerate(feature.parts):
            length = sum(math.dist(a, b) for a, b in zip(points, points[1:]))
            sid = identifiers.segment_id(feature.route_id, part_index, points)
            segment = Segment(version, sid, feature.route_id, points, length, shelter)
            result.segments.append(segment)
            result.provenance[sid] = {"source_route_id": feature.route_id, "source_fid": feature.source_fid,
                                      "source_part_index": part_index, "source_vertex_start": 0,
                                      "source_vertex_end": len(points)-1,
                                      "operation": "preserve_source_part", "length_3d_m": length}
            u, v = identifiers.node_id(points[0]), identifiers.node_id(points[-1])
            for nid, point in [(u, points[0]), (v, points[-1])]:
                if nid in result.nodes and result.nodes[nid] != point:
                    raise ContractError("node identifier collision")
                result.nodes[nid] = point
            if u == v:
                issue("closed_part_retained")
            if attributes["Direction"] in {0, 1}:
                result.edges.append(Edge(identifiers.edge_id(sid, False), u, v, segment))
            if attributes["Direction"] in {0, -1}:
                result.edges.append(Edge(identifiers.edge_id(sid, True), v, u, segment, reversed=True))
    if not result.segments:
        raise ContractError("no enabled segments remain in the selected region")
    return result
