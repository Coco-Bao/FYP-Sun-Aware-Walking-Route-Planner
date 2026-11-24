"""Provisional direct-sun exposure on a versioned 3D pedestrian network.

The model treats each Building polygon as a vertical prism spanning its
BaseHeight and TopHeight. At each route sample, a ray goes from 1.5 m above the
route Z toward the sun. This is a geometry pilot, not field-validated shade.

Run with scripts/compute_exposure.py; input and output paths are explicit.
Solar position uses NOAA's approximate equations:
https://gml.noaa.gov/grad/solcalc/solareqns.PDF
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from html import escape
import hashlib
import json
import importlib.metadata
from math import asin, atan2, ceil, cos, degrees, dist, isfinite, pi, radians, sin, tan
from pathlib import Path
import sys
from time import perf_counter

import pyogrio
from pyproj import Transformer
from shapely import make_valid, union_all
from shapely.affinity import translate
from shapely.geometry import LineString, box
from shapely.strtree import STRtree

from .network.io import load_package
from .network.readers import fingerprint_database
from .shelter import FIXED_COVER_POLICY, fixed_cover_source

HK_TIME = timezone(timedelta(hours=8))
MODEL_VERSION = "vertical-prism-route-ray-sampling-v1"
ZERO_HEIGHT_MODEL_VERSION = "vertical-prism-route-ray-sampling-zero-missing-v1"


def solar_position(when: datetime, latitude: float, longitude: float) -> tuple[float, float]:
    """Approximate solar elevation and azimuth clockwise from north, in degrees."""
    if when.tzinfo is None or when.utcoffset() is None:
        raise ValueError("timestamp must include a timezone")
    local = when.astimezone(HK_TIME)
    days = 366 if local.year % 4 == 0 and (local.year % 100 != 0 or local.year % 400 == 0) else 365
    hour = local.hour + local.minute / 60 + local.second / 3600
    gamma = 2 * pi / days * (local.timetuple().tm_yday - 1 + (hour - 12) / 24)
    eqtime = 229.18 * (
        0.000075 + 0.001868 * cos(gamma) - 0.032077 * sin(gamma)
        - 0.014615 * cos(2 * gamma) - 0.040849 * sin(2 * gamma)
    )
    decl = (
        0.006918 - 0.399912 * cos(gamma) + 0.070257 * sin(gamma)
        - 0.006758 * cos(2 * gamma) + 0.000907 * sin(2 * gamma)
        - 0.002697 * cos(3 * gamma) + 0.00148 * sin(3 * gamma)
    )
    hour_angle = radians((hour * 60 + eqtime + 4 * longitude - 480) / 4 - 180)
    lat = radians(latitude)
    elevation = asin(sin(lat) * sin(decl) + cos(lat) * cos(decl) * cos(hour_angle))
    azimuth = atan2(
        -cos(decl) * sin(hour_angle),
        sin(decl) * cos(lat) - cos(decl) * sin(lat) * cos(hour_angle),
    )
    return degrees(elevation), degrees(azimuth) % 360


def polygon_parts(geometry):
    if geometry.is_empty:
        return
    if geometry.geom_type == "Polygon":
        yield geometry
    elif geometry.geom_type in {"MultiPolygon", "GeometryCollection"}:
        for part in geometry.geoms:
            yield from polygon_parts(part)


def line_parts(geometry):
    if geometry.is_empty:
        return
    if geometry.geom_type == "LineString":
        yield geometry
    elif geometry.geom_type in {"MultiLineString", "GeometryCollection"}:
        for part in geometry.geoms:
            yield from line_parts(part)


def interpolate_3d(points, distance: float) -> tuple[float, float, float]:
    remaining = distance
    for index, (a, b) in enumerate(zip(points, points[1:])):
        length = dist(a, b)
        if remaining <= length or index == len(points) - 2:
            f = min(1.0, max(0.0, remaining / length)) if length else 0.0
            return tuple(a[k] + f * (b[k] - a[k]) for k in range(3))
        remaining -= length
    return tuple(points[-1])


@dataclass
class BuildingIndex:
    known_shapes: list
    known_base_top: list[tuple[float, float]]
    unknown_shapes: list
    known_tree: STRtree | None
    unknown_tree: STRtree | None
    known_top_max: float
    unknown_distance_cap_m: float
    solar_elevation: float
    solar_azimuth: float

    def classify(self, xyz: tuple[float, float, float], receiver_offset_m: float) -> str:
        x, y, z = xyz
        receiver_z = z + receiver_offset_m
        slope = tan(radians(self.solar_elevation))
        ux, uy = sin(radians(self.solar_azimuth)), cos(radians(self.solar_azimuth))
        known_distance = max(0.0, (self.known_top_max - receiver_z) / slope)
        if self.known_tree is not None and known_distance > 0:
            ray = LineString([(x, y), (x + known_distance * ux, y + known_distance * uy)])
            for index in self.known_tree.query(ray):
                base, top = self.known_base_top[int(index)]
                if top <= receiver_z:
                    continue
                for line in line_parts(ray.intersection(self.known_shapes[int(index)])):
                    coords = list(line.coords)
                    if len(coords) < 2:
                        continue
                    distances = [(px - x) * ux + (py - y) * uy for px, py in (coords[0], coords[-1])]
                    near, far = min(distances), max(distances)
                    if far - near > 1e-7 and max(0.0, near, (base - receiver_z) / slope) < min(far, (top - receiver_z) / slope):
                        return "shaded"
        if self.unknown_tree is not None:
            cap = self.unknown_distance_cap_m
            ray = LineString([(x, y), (x + cap * ux, y + cap * uy)])
            for index in self.unknown_tree.query(ray):
                if any(line.length > 1e-7 for line in line_parts(ray.intersection(self.unknown_shapes[int(index)]))):
                    return "uncertain"
        return "sunlit"


def load_building_index(path: Path, route_bounds: tuple[float, float, float, float],
                        minimum_receiver_z: float, elevation: float, azimuth: float,
                        missing_height_policy: str = "uncertain"):
    import numpy as np
    from pyproj import CRS

    info = pyogrio.read_info(path, layer="Building")
    if CRS.from_user_input(info["crs"]).to_epsg() != 2326:
        raise ValueError("Building must use EPSG:2326 XY")
    # A territory-wide known top is the explicit height cap for casters with
    # missing height. It is conservative but cannot guarantee completeness for
    # an unknown building taller than every known building.
    heights = pyogrio.read_dataframe(path, layer="Building", columns=["TopHeight"], read_geometry=False)
    global_known_top = float(np.nanmax(heights["TopHeight"].to_numpy(dtype=float)))
    cap = max(0.0, (global_known_top - minimum_receiver_z) / tan(radians(elevation)))
    ux, uy = sin(radians(azimuth)), cos(radians(azimuth))
    route_rectangle = box(*route_bounds)
    full_region = union_all([route_rectangle, translate(route_rectangle, xoff=cap * ux, yoff=cap * uy)]).convex_hull
    frame = pyogrio.read_dataframe(path, layer="Building", bbox=full_region.bounds,
                                  columns=["BuildingID", "BaseHeight", "TopHeight", "BuildingBlockType", "Status"])
    frame = frame[frame.geometry.intersects(full_region)]
    known_shapes, known_base_top, unknown_shapes = [], [], []
    repaired = 0
    if missing_height_policy not in {"zero", "uncertain"}:
        raise ValueError("missing_height_policy must be zero or uncertain")
    ignored_parts = 0
    for row in frame.itertuples():
        geometry = row.geometry
        if not geometry.is_valid:
            geometry = make_valid(geometry)
            repaired += 1
        base, top = row.BaseHeight, row.TopHeight
        known = base is not None and top is not None and isfinite(base) and isfinite(top) and top > base
        for polygon in polygon_parts(geometry):
            if known:
                known_shapes.append(polygon)
                known_base_top.append((float(base), float(top)))
            elif missing_height_policy == "zero":
                # Zero relative height means no shadow-casting solid; TopHeight
                # itself is an absolute elevation and must not be set to zero.
                ignored_parts += 1
            else:
                unknown_shapes.append(polygon)
    max_known_top = max((v[1] for v in known_base_top), default=minimum_receiver_z)
    model = BuildingIndex(known_shapes, known_base_top, unknown_shapes,
                          STRtree(known_shapes) if known_shapes else None,
                          STRtree(unknown_shapes) if unknown_shapes else None,
                          max_known_top, cap, elevation, azimuth)
    metadata = {
        "building_records_in_caster_region": len(frame),
        "known_polygon_parts": len(known_shapes),
        "height_missing_or_invalid_polygon_parts": len(unknown_shapes) + ignored_parts,
        "height_missing_or_invalid_ignored_polygon_parts": ignored_parts,
        "geometry_repaired_records": repaired,
        "global_known_top_m": global_known_top,
        "local_known_top_m": max_known_top,
        "unknown_height_cap_m": global_known_top,
        "maximum_sunward_search_m": cap,
        "caster_region_bounds_epsg2326": list(full_region.bounds),
        "caster_region_wkt": full_region.wkt,
    }
    return model, metadata


def svg_document(title, subtitle, core_bounds, buildings, roads, legend):
    x0, y0, x1, y1 = core_bounds
    width, height = 1150, 1050
    mx, my, mw, mh = 65, 150, 1020, 820
    scale = min(mw / (x1 - x0), mh / (y1 - y0))
    ox, oy = mx + (mw - (x1 - x0) * scale) / 2, my + (mh - (y1 - y0) * scale) / 2

    def xy(x, y):
        return f"{ox + (x - x0) * scale:.2f},{oy + (y1 - y) * scale:.2f}"

    shapes = []
    for shape in buildings:
        if not shape.intersects(box(*core_bounds)):
            continue
        for poly in polygon_parts(shape.simplify(0.8, preserve_topology=True)):
            rings = [poly.exterior, *poly.interiors]
            d = " ".join("M " + " L ".join(xy(x, y) for x, y in ring.coords) + " Z" for ring in rings)
            shapes.append(f'<path d="{d}" fill="#d9e1e5" fill-rule="evenodd" stroke="#b3c2ca" stroke-width="0.45"/>')
    lines = []
    for a, b, color, stroke_width in roads:
        lines.append(f'<path d="M {xy(a[0], a[1])} L {xy(b[0], b[1])}" fill="none" stroke="{color}" stroke-width="{stroke_width}" stroke-linecap="round"/>')
    legend_svg = []
    lx = 68
    for color, label in legend:
        legend_svg.append(f'<line x1="{lx}" y1="1010" x2="{lx+25}" y2="1010" stroke="{color}" stroke-width="6"/>')
        legend_svg.append(f'<text x="{lx+32}" y="1016" font-size="16">{escape(label)}</text>')
        lx += 195
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">
<rect width="100%" height="100%" fill="white"/>
<text x="65" y="50" font-family="Arial,sans-serif" font-size="29" font-weight="bold" fill="#16374d">{escape(title)}</text>
<text x="65" y="84" font-family="Arial,sans-serif" font-size="17" fill="#345267">{escape(subtitle)}</text>
<text x="65" y="114" font-family="Arial,sans-serif" font-size="16" fill="#345267">EPSG:2326; central study core; provisional geometry model</text>
<defs><clipPath id="map"><rect x="{ox}" y="{oy}" width="{(x1-x0)*scale}" height="{(y1-y0)*scale}"/></clipPath></defs>
<rect x="{ox}" y="{oy}" width="{(x1-x0)*scale}" height="{(y1-y0)*scale}" fill="#f8fafb" stroke="#9eb3c0"/>
<g clip-path="url(#map)">{''.join(shapes)}{''.join(lines)}</g>
<g font-family="Arial,sans-serif" fill="#183448">{''.join(legend_svg)}</g>
</svg>'''


def main(argv=None):
    started = perf_counter()
    timings = {}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--network", type=Path, required=True, help="versioned network package directory")
    parser.add_argument("--buildings", type=Path, required=True, help="Building_Outline FileGDB")
    parser.add_argument("--timestamp", required=True, help="ISO 8601 instant including timezone")
    parser.add_argument("--sample-spacing-m", type=float, default=5.0)
    parser.add_argument("--receiver-offset-m", type=float, default=1.5)
    parser.add_argument("--missing-height-policy", choices=("zero", "uncertain"), default="zero",
                        help="zero: missing-height buildings cast no shadow (default); uncertain: preserve unknown rays")
    parser.add_argument("--output", type=Path, required=True, help="new output directory")
    args = parser.parse_args(argv)
    if args.output.exists():
        parser.error("output directory already exists; choose a new directory")
    if not isfinite(args.sample_spacing_m) or args.sample_spacing_m <= 0:
        parser.error("sample spacing must be positive")
    if not isfinite(args.receiver_offset_m):
        parser.error("receiver offset must be finite")
    when = datetime.fromisoformat(args.timestamp)
    if when.tzinfo is None or when.utcoffset() is None:
        parser.error("timestamp must include a timezone")
    stage_started = perf_counter()
    network = load_package(args.network)
    timings["network_load_s"] = perf_counter() - stage_started
    xs = [p[0] for s in network.segments for p in s.geometry_3d]
    ys = [p[1] for s in network.segments for p in s.geometry_3d]
    zs = [p[2] for s in network.segments for p in s.geometry_3d]
    # Use the configuration bound to this network, not a mutable checkout file.
    config = network.settings
    west, south, east, north = config["bbox_wgs84"]
    longitude, latitude = (west + east) / 2, (south + north) / 2
    elevation, azimuth = solar_position(when, latitude, longitude)
    if elevation <= 0:
        parser.error("sun must be above the horizon for this pilot")
    core_transform = Transformer.from_crs(4326, 2326, always_xy=True)
    core_bounds = (*core_transform.transform(west, south), *core_transform.transform(east, north))
    print(f"Loading buildings for solar elevation {elevation:.2f}°, azimuth {azimuth:.2f}°...", flush=True)
    stage_started = perf_counter()
    model, buildings_meta = load_building_index(args.buildings, (min(xs), min(ys), max(xs), max(ys)),
                                                min(zs) + args.receiver_offset_m, elevation, azimuth,
                                                args.missing_height_policy)
    timings["building_load_and_index_s"] = perf_counter() - stage_started
    args.output.mkdir(parents=True)
    samples_csv = args.output / "samples.csv"
    segments_csv = args.output / "segments.csv"
    height_roads, shade_roads = [], []
    records = []
    counts = {"sunlit": 0, "shaded": 0, "uncertain": 0}
    stage_started = perf_counter()
    with samples_csv.open("w", encoding="utf-8", newline="") as sample_file, segments_csv.open("w", encoding="utf-8", newline="") as segment_file:
        samples_writer = csv.writer(sample_file)
        segments_writer = csv.writer(segment_file)
        samples_writer.writerow(["segment_id", "sample_index", "x", "y", "route_z_m", "receiver_z_m", "direct_sun_status"])
        segments_writer.writerow(["segment_id", "source_route_id", "length_3d_m", "route_z_min_m", "route_z_max_m", "route_z_mean_m", "shelter_class", "samples_sunlit", "samples_shaded", "samples_uncertain", "sun_fraction", "sun_fraction_lower", "sun_fraction_upper", "fixed_cover_source"])
        for i, segment in enumerate(network.segments):
            cover = fixed_cover_source(segment, network)
            n = max(1, ceil(segment.length_m / args.sample_spacing_m))
            status_counts = {"sunlit": 0, "shaded": 0, "uncertain": 0}
            points = segment.geometry_3d
            for j in range(n):
                a = interpolate_3d(points, segment.length_m * j / n)
                b = interpolate_3d(points, segment.length_m * (j + 1) / n)
                mid = interpolate_3d(points, segment.length_m * (j + 0.5) / n)
                status = "shaded" if cover else model.classify(mid, args.receiver_offset_m)
                status_counts[status] += 1
                counts[status] += 1
                samples_writer.writerow([segment.segment_id, j, mid[0], mid[1], mid[2], mid[2] + args.receiver_offset_m, status])
                shade_color = "#8064ac" if cover else {"sunlit": "#e87534", "shaded": "#3478a8", "uncertain": "#ad63a7"}[status]
                shade_roads.append((a, b, shade_color, 2.3))
            z_points = [p[2] for p in points]
            mean_z = sum((a[2] + b[2]) / 2 * dist(a, b) for a, b in zip(points, points[1:])) / segment.length_m
            height_color = "#5792bd" if mean_z < 5 else "#51a88c" if mean_z < 15 else "#efaf4d" if mean_z < 30 else "#c35b64"
            height_roads.extend((a, b, height_color, 1.9) for a, b in zip(points, points[1:]))
            lower = status_counts["sunlit"] / n
            upper = (status_counts["sunlit"] + status_counts["uncertain"]) / n
            fraction = lower if status_counts["uncertain"] == 0 else None
            segments_writer.writerow([segment.segment_id, segment.source_route_id, segment.length_m,
                                      min(z_points), max(z_points), mean_z, segment.shelter_class,
                                      status_counts["sunlit"], status_counts["shaded"], status_counts["uncertain"],
                                      "" if fraction is None else fraction, lower, upper, cover or ""])
            records.append({"segment_id": segment.segment_id,
                            "status": "confirmed_covered" if cover else "computed" if fraction is not None else "missing",
                            "sun_fraction": fraction})
            if (i + 1) % 1000 == 0:
                print(f"Classified {i+1}/{len(network.segments)} segments", flush=True)
    timings["classification_and_csv_s"] = perf_counter() - stage_started
    stage_started = perf_counter()
    meta = {
        "model_version": "vertical-prism-route-ray-sampling-fixed-cover-" + args.missing_height_policy + "-v2",
        "fixed_cover_policy": FIXED_COVER_POLICY,
        "fixed_cover_segment_counts": {source: sum(fixed_cover_source(s, network) == source for s in network.segments)
                                       for source in ("indoor", "covered_footbridge")},
        "missing_height_policy": args.missing_height_policy,
        "network_version": network.version,
        "network_source_sha256": network.source_sha256,
        "building_source_sha256": fingerprint_database(args.buildings),
        "timestamp": when.isoformat(),
        "solar_elevation_deg": elevation,
        "solar_azimuth_deg_clockwise_from_north": azimuth,
        "solar_position_source": "NOAA approximate solar equations",
        "sample_spacing_max_3d_m": args.sample_spacing_m,
        "receiver_offset_above_route_m": args.receiver_offset_m,
        "route_bounds_epsg2326": [min(xs), min(ys), max(xs), max(ys)],
        "core_bounds_epsg2326": core_bounds,
        "network_segments": len(network.segments),
        "sample_counts": counts,
        "complete_segments": sum(r["status"] in {"computed", "confirmed_covered"} for r in records),
        "confirmed_covered_segments": sum(r["status"] == "confirmed_covered" for r in records),
        "uncertain_segments": sum(r["status"] == "missing" for r in records),
        "limitations": [
            "Building BaseHeight/TopHeight vertical datum needs source confirmation",
            "building footprints are solid vertical prisms; roof setbacks, underpasses and overhangs are omitted",
            "fixed cover uses source Location and WeatherProof attributes",
            "missing-height buildings are assumed not to cast shadows" if args.missing_height_policy == "zero" else
            "missing-height buildings beyond the known-height cap are not assessed",
            "trees, terrain, clouds and small shelters are omitted",
            "midpoint sampling approximates sunlit length on each 3D segment",
            "computed means model output, not field-validated exposure",
        ],
        **buildings_meta,
    }
    (args.output / "summary.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    version_inputs = {key: meta[key] for key in ["model_version", "building_source_sha256",
                                                "sample_spacing_max_3d_m", "receiver_offset_above_route_m"]}
    version_suffix = hashlib.sha256(json.dumps(version_inputs, sort_keys=True).encode("utf-8")).hexdigest()[:16]
    exposure = {"interface_version": "1.0", "network_version": network.version,
                "exposure_version": meta["model_version"] + "-" + version_suffix,
                "timestamp": when.isoformat(), "records": records}
    (args.output / "exposure_snapshot.development.json").write_text(json.dumps(exposure, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    all_shapes = model.known_shapes + model.unknown_shapes
    (args.output / "route_heights.svg").write_text(svg_document(
        "Central walking network: route elevation", "Colour shows mean source Z of each route segment (HKPD metres)",
        core_bounds, all_shapes, height_roads,
        [("#5792bd", "below 5 m"), ("#51a88c", "5–15 m"), ("#efaf4d", "15–30 m"), ("#c35b64", "30 m and above")]
    ), encoding="utf-8")
    (args.output / "route_direct_sun.svg").write_text(svg_document(
        "Central walking network: building direct-sun pilot", f"{when.isoformat()}; sun elevation {elevation:.1f}°, azimuth {azimuth:.1f}°; samples at route Z + {args.receiver_offset_m:g} m",
        core_bounds, all_shapes, shade_roads,
        [("#e87534", "direct sun"), ("#3478a8", "building shade"), ("#8064ac", "fixed shelter"), ("#ad63a7", "height uncertain")]
    ), encoding="utf-8")
    timings["fingerprint_and_export_s"] = perf_counter() - stage_started
    timings["total_s"] = perf_counter() - started
    generated = sorted(args.output.iterdir())
    execution = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "python": sys.version,
        "dependencies": {name: importlib.metadata.version(name) for name in
                         ["geopandas", "pyogrio", "pyproj", "shapely", "numpy"]},
        "runtime_source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "timings_s": timings,
        "timing_scope": "one offline run; includes source fingerprinting and output export; excludes execution.json hashing/write",
        "file_sha256": {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in generated},
    }
    (args.output / "execution.json").write_text(json.dumps(execution, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: meta[k] for k in ["network_version", "network_segments", "sample_counts", "complete_segments", "uncertain_segments", "building_records_in_caster_region", "maximum_sunward_search_m"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
