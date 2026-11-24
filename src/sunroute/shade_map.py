"""Load a version-bound, fixed-time route-height-shadow visualization."""
from __future__ import annotations

import csv
from datetime import datetime
from itertools import groupby
import json
import math
from pathlib import Path

from .contracts import ContractError, aware_utc
from .shelter import FIXED_COVER_POLICY, fixed_cover_source


def _point_at(points, distance):
    remaining = distance
    for index, (a, b) in enumerate(zip(points, points[1:])):
        length = math.dist(a, b)
        if remaining <= length or index == len(points) - 2:
            fraction = min(1.0, max(0.0, remaining / length)) if length else 0.0
            return tuple(a[k] + fraction * (b[k] - a[k]) for k in range(3))
        remaining -= length
    return tuple(points[-1])


def _interval_geometry(points, start, end):
    result = [_point_at(points, start)]
    length = 0.0
    for a, b in zip(points, points[1:]):
        length += math.dist(a, b)
        if start < length < end:
            result.append(tuple(b))
    result.append(_point_at(points, end))
    return [[p[0], p[1]] for p in result]


def load_shade_map(directory: Path, network, exposure) -> dict:
    """Keep sample colors and the routing snapshot tied to the same network/time."""
    if exposure is None:
        raise ContractError("shade map requires a matching exposure snapshot")
    summary = json.loads((directory / "summary.json").read_text(encoding="utf-8"))
    if summary.get("network_version") != network.version or summary.get("network_source_sha256") != network.source_sha256:
        raise ContractError("shade map network version or source fingerprint mismatch")
    if aware_utc(datetime.fromisoformat(summary["timestamp"])) != aware_utc(exposure.timestamp):
        raise ContractError("shade map and exposure snapshot use different instants")
    if not exposure.exposure_version.startswith(summary["model_version"] + "-"):
        raise ContractError("shade map and exposure snapshot use different models")
    spacing = float(summary["sample_spacing_max_3d_m"])
    policy = summary.get("fixed_cover_policy")
    if policy is not None and policy != FIXED_COVER_POLICY:
        raise ContractError("unknown fixed cover policy")
    offset = float(summary["receiver_offset_above_route_m"])
    if not math.isfinite(spacing) or spacing <= 0 or not math.isfinite(offset):
        raise ContractError("invalid shade map sampling parameters")
    segments = {s.segment_id: s for s in network.segments}
    pieces = []
    counts = {"sunlit": 0, "shaded": 0, "uncertain": 0}
    seen = set()
    with (directory / "samples.csv").open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ["segment_id", "sample_index", "x", "y", "route_z_m", "receiver_z_m", "direct_sun_status"]:
            raise ContractError("shade map sample columns do not match the pilot format")
        for sid, group in groupby(reader, key=lambda row: row["segment_id"]):
            if sid in seen or sid not in segments:
                raise ContractError("shade map contains a duplicate or unknown segment")
            seen.add(sid)
            segment = segments[sid]
            cover = fixed_cover_source(segment, network) if policy else None
            rows = list(group)
            n = max(1, math.ceil(segment.length_m / spacing))
            if len(rows) != n:
                raise ContractError("shade map sample count disagrees with segment length")
            observed = {"sunlit": 0, "shaded": 0, "uncertain": 0}
            for index, row in enumerate(rows):
                status = row["direct_sun_status"]
                if int(row["sample_index"]) != index or status not in counts:
                    raise ContractError("shade map sample index or status is invalid")
                if cover and status != "shaded":
                    raise ContractError("fixed shelter samples must be shaded")
                mid = _point_at(segment.geometry_3d, segment.length_m * (index + .5) / n)
                actual = (float(row["x"]), float(row["y"]), float(row["route_z_m"]))
                if math.dist(mid, actual) > .01 or abs(float(row["receiver_z_m"]) - mid[2] - offset) > .01:
                    raise ContractError("shade map sample coordinates disagree with network geometry")
                observed[status] += 1
                counts[status] += 1
                pieces.append(dict(segment_id=sid, status=status, fixed_cover_source=cover, geometry_2d=_interval_geometry(
                    segment.geometry_3d, segment.length_m * index / n, segment.length_m * (index + 1) / n)))
            record = exposure.records.get(sid)
            expected = observed["sunlit"] / n if not observed["uncertain"] else None
            expected_status = "confirmed_covered" if cover else "computed" if expected is not None else "missing"
            if record is None or record.status != expected_status or record.sun_fraction != expected:
                raise ContractError("shade map samples disagree with exposure snapshot")
    if seen != set(segments) or counts != summary["sample_counts"]:
        raise ContractError("shade map does not cover the declared network and sample counts")
    return dict(network_version=network.version, exposure_version=exposure.exposure_version,
                timestamp=exposure.timestamp.isoformat(), sample_spacing_max_3d_m=spacing,
                receiver_offset_above_route_m=offset, counts=counts, pieces=pieces)
