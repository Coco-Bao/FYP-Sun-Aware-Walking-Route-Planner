"""Date-independent, top-filled building horizon profiles.

This deliberately differs from shadow.py: a valid TopHeight fills the footprint
downwards, regardless of BaseHeight. Terrain and real undercroft gaps are omitted.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
import hashlib
import json
from math import ceil, dist, isfinite
from pathlib import Path

import numpy as np
import pyogrio
from pyproj import CRS
import shapely
from shapely import STRtree

from .shadow import interpolate_3d, polygon_parts, solar_position
from .shelter import FIXED_COVER_POLICY, fixed_cover_source

MODEL_VERSION = "top-filled-building-horizon-nearest-azimuth-v1"


def directions(step_deg):
    if not isfinite(step_deg) or step_deg <= 0:
        raise ValueError("azimuth step must be positive and finite")
    n = round(360 / step_deg)
    if n < 4 or n > 36000 or not np.isclose(n * step_deg, 360, atol=1e-9, rtol=0):
        raise ValueError("azimuth step must divide 360 (4..36000 bins)")
    a = np.arange(n) * step_deg
    return np.column_stack((np.sin(np.radians(a)), np.cos(np.radians(a))))


def ray_box_intervals(xy, vectors, bounds):
    """Slab intersections: arrays shaped (boxes, rays), including axis rays."""
    lo = np.full((len(bounds), len(vectors)), -np.inf)
    hi = np.full_like(lo, np.inf)
    for axis in (0, 1):
        v = vectors[:, axis]
        parallel = np.abs(v) < 1e-12
        divisor = np.where(parallel, 1., v)
        a = (bounds[:, axis, None] - xy[axis]) / divisor
        b = (bounds[:, axis + 2, None] - xy[axis]) / divisor
        low, high = np.minimum(a, b), np.maximum(a, b)
        outside = (xy[axis] < bounds[:, axis]) | (xy[axis] > bounds[:, axis + 2])
        low[:, parallel] = np.where(outside[:, None], np.inf, -np.inf)
        high[:, parallel] = np.where(outside[:, None], -np.inf, np.inf)
        lo = np.maximum(lo, low)
        hi = np.minimum(hi, high)
    return np.maximum(lo, 0), hi


@dataclass
class Cell:
    shapes: np.ndarray
    tops: np.ndarray
    tree: STRtree


class TopHeightIndex:
    """Exact at requested directions; cell bounds prune without a distance cap.

    Cell bounding rectangles and maximum tops give upper bounds on every ray's
    possible horizon. A cell is skipped only if it cannot raise that horizon.
    All supplied buildings remain eligible, including distant ones.
    """
    def __init__(self, shapes, tops, cell_size_m=500.):
        if not isfinite(cell_size_m) or cell_size_m <= 0:
            raise ValueError("cell size must be positive")
        self.shapes = np.asarray(shapes, dtype=object)
        self.tops = np.asarray(tops, dtype=np.float64)
        if len(self.shapes) != len(self.tops) or not np.isfinite(self.tops).all():
            raise ValueError("invalid building arrays")
        self.tree = STRtree(self.shapes)
        bounds = shapely.bounds(self.shapes)
        groups = {}
        for i, b in enumerate(bounds):
            key = tuple(np.floor(((b[:2] + b[2:]) / 2) / cell_size_m).astype(int))
            groups.setdefault(key, []).append(i)
        self.cells, cb, ct = [], [], []
        for ids in groups.values():
            ids = np.asarray(ids)
            shapes_here = self.shapes[ids]
            self.cells.append(Cell(shapes_here, self.tops[ids], STRtree(shapes_here)))
            bb = bounds[ids]
            cb.append([bb[:, 0].min(), bb[:, 1].min(), bb[:, 2].max(), bb[:, 3].max()])
            ct.append(self.tops[ids].max())
        self.cell_bounds = np.asarray(cb, dtype=float).reshape(-1, 4)
        self.cell_tops = np.asarray(ct)
        self.metadata = {}

    def profile(self, xyz, azimuths_deg):
        az = np.asarray(azimuths_deg, dtype=float)
        if az.ndim != 1 or not np.isfinite(az).all() or not np.isfinite(xyz).all():
            raise ValueError("finite XYZ and one-dimensional azimuths required")
        v = np.column_stack((np.sin(np.radians(az)), np.cos(np.radians(az))))
        horizon = np.zeros(len(v), dtype=np.float64)
        if not len(self.cells):
            return horizon
        point = shapely.Point(*xyz[:2])
        inside = self.tree.query(point, predicate="within")
        if len(inside) and np.any(self.tops[inside] > xyz[2]):
            return np.full(len(v), 90.)
        near, far = ray_box_intervals(xyz[:2], v, self.cell_bounds)
        dz = self.cell_tops - xyz[2]
        possible = (far >= near) & (far > 0) & (dz[:, None] > 0)
        upper = np.where(possible, np.degrees(np.arctan2(np.maximum(dz[:, None], 0), near)), 0)
        # High potential cells first, making subsequent upper-bound pruning useful.
        order = np.argsort(-upper.max(axis=1))
        for ci in order:
            bins = np.flatnonzero((upper[ci] + 1e-10 > horizon) & possible[ci])
            if not len(bins):
                continue
            cell = self.cells[ci]
            # Only the part inside this cell can hit its polygons. Once a horizon
            # exists, even the cell's tallest roof cannot improve it beyond this
            # distance; clip there as well, with a small boundary tolerance.
            limit = np.full(len(bins), np.inf)
            raised = horizon[bins] > 0
            limit[raised] = dz[ci] / np.tan(np.radians(horizon[bins][raised]))
            start = np.asarray(xyz[:2]) + v[bins] * np.maximum(0, near[ci, bins, None] - 1e-6)
            end = np.asarray(xyz[:2]) + v[bins] * (np.minimum(far[ci, bins], limit)[:, None] + 1e-6)
            lines = shapely.linestrings(np.stack((start, end), axis=1))
            pairs = cell.tree.query(lines, predicate="intersects")
            if not pairs.shape[1]:
                continue
            ri, bi = pairs
            valid = cell.tops[bi] > xyz[2]
            ri, bi = ri[valid], bi[valid]
            cross = shapely.intersection(lines[ri], cell.shapes[bi])
            # Match existing shadow engine's positive-length intersection convention.
            valid = shapely.length(cross) > 1e-7
            if valid.any():
                ds = shapely.distance(point, cross[valid])
                angles = np.degrees(np.arctan2(cell.tops[bi[valid]] - xyz[2], ds))
                np.maximum.at(horizon, bins[ri[valid]], angles)
            if np.all(horizon == 90):
                break
        return horizon

    def reference_profile(self, xyz, azimuths_deg):
        """Unpruned all-building reference, for small validation batches only."""
        if not len(self.shapes):
            return np.zeros(len(azimuths_deg))
        bounds = shapely.total_bounds(self.shapes)
        corners = np.array([[bounds[0], bounds[1]], [bounds[0], bounds[3]],
                            [bounds[2], bounds[1]], [bounds[2], bounds[3]]])
        reach = np.linalg.norm(corners - xyz[:2], axis=1).max() + 1
        az = np.radians(azimuths_deg)
        end = np.asarray(xyz[:2]) + np.column_stack((np.sin(az), np.cos(az))) * reach
        lines = shapely.linestrings(np.stack((np.broadcast_to(xyz[:2], end.shape), end), axis=1))
        ri, bi = self.tree.query(lines, predicate="intersects")
        cross = shapely.intersection(lines[ri], self.shapes[bi])
        valid = (self.tops[bi] > xyz[2]) & (shapely.length(cross) > 1e-7)
        ds = shapely.distance(shapely.Point(*xyz[:2]), cross[valid])
        angles = np.degrees(np.arctan2(self.tops[bi[valid]] - xyz[2], ds))
        result = np.zeros(len(az))
        np.maximum.at(result, ri[valid], angles)
        return result


def load_top_height_index(path, cell_size_m=500.):
    info = pyogrio.read_info(path, layer="Building")
    if CRS.from_user_input(info["crs"]).to_epsg() != 2326:
        raise ValueError("buildings must use EPSG:2326")
    frame = pyogrio.read_dataframe(path, layer="Building", columns=["TopHeight"])
    shapes, tops = [], []
    ignored = repaired = 0
    for row in frame.itertuples():
        if row.TopHeight is None or not isfinite(row.TopHeight) or row.geometry is None or row.geometry.is_empty:
            ignored += 1
            continue
        geom = row.geometry
        if not geom.is_valid:
            geom = shapely.make_valid(geom)
            repaired += 1
        for p in polygon_parts(geom):
            shapes.append(shapely.force_2d(p))
            tops.append(float(row.TopHeight))
    index = TopHeightIndex(shapes, tops, cell_size_m)
    index.metadata = {"source_records": len(frame), "polygon_parts": len(shapes),
                      "ignored_missing_top_or_geometry": ignored, "repaired_records": repaired,
                      "cells": len(index.cells), "cell_size_m": cell_size_m,
                      "coverage": "all valid TopHeight footprints in input database; no distance cutoff",
                      "base_height_policy": "ignored; valid TopHeight alone is sufficient"}
    return index


def make_samples(network, spacing_m=5., receiver_offset_m=1.5):
    if not isfinite(spacing_m) or spacing_m <= 0 or not isfinite(receiver_offset_m):
        raise ValueError("invalid sampling parameters")
    rows, segments = [], []
    for s in network.segments:
        start = len(rows)
        cover = fixed_cover_source(s, network)
        n = max(1, ceil(s.length_m / spacing_m))
        for j in range(n):
            along = s.length_m * (j + .5) / n
            x, y, z = interpolate_3d(s.geometry_3d, along)
            rows.append((x, y, z + receiver_offset_m, along, s.length_m / n))
        segments.append({"segment_id": s.segment_id, "length_m": s.length_m,
                         "start": start, "stop": len(rows), "fixed_cover_source": cover})
    return np.asarray(rows, dtype=np.float64).reshape(-1, 5), segments


def sha256_file(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


class HorizonPackage:
    def __init__(self, directory, network_version=None):
        directory = Path(directory)
        self.manifest = json.loads((directory / "manifest.json").read_text())
        m = self.manifest
        if m.get("model_version") != MODEL_VERSION or m.get("complete") is not True:
            raise ValueError("incomplete or unsupported horizon package")
        if network_version is not None and m["network_version"] != network_version:
            raise ValueError("horizon network version mismatch")
        if set(m["file_sha256"]) != {"samples.npy", "horizon.npy", "segments.json"}:
            raise ValueError("incomplete horizon file list")
        for name, digest in m["file_sha256"].items():
            if sha256_file(directory / name) != digest:
                raise ValueError(f"horizon checksum mismatch: {name}")
        self.samples = np.load(directory / "samples.npy", mmap_mode="r", allow_pickle=False)
        self.horizon = np.load(directory / "horizon.npy", mmap_mode="r", allow_pickle=False)
        self.segments = json.loads((directory / "segments.json").read_text())
        self.step = m["azimuth_step_deg"]
        bins = len(directions(self.step))
        if self.samples.shape != (m["sample_count"], 5) or self.horizon.shape != (m["sample_count"], bins):
            raise ValueError("invalid horizon array shape")
        if self.horizon.dtype != np.float32 or not np.isfinite(self.horizon).all() or np.any((self.horizon < 0) | (self.horizon > 90)):
            raise ValueError("invalid horizon angles")
        if not np.isfinite(self.samples).all() or np.any(self.samples[:, 4] <= 0):
            raise ValueError("invalid samples")
        offset = 0
        for s in self.segments:
            if s["start"] != offset or not offset < s["stop"] <= len(self.samples):
                raise ValueError("invalid segment sample ranges")
            if not np.isclose(self.samples[s["start"]:s["stop"], 4].sum(), s["length_m"]):
                raise ValueError("segment length mismatch")
            offset = s["stop"]
        if offset != len(self.samples) or len({s["segment_id"] for s in self.segments}) != len(self.segments):
            raise ValueError("invalid segment coverage")
        self.by_segment = {s["segment_id"]: s for s in self.segments}

    def sunlit(self, elevation_deg, azimuth_deg, sample_indices=None):
        if not np.isfinite(elevation_deg).all() or not np.isfinite(azimuth_deg).all():
            raise ValueError("solar direction must be finite")
        if np.any(np.asarray(elevation_deg) > 90):
            raise ValueError("solar elevation exceeds 90 degrees")
        bins = np.floor((np.asarray(azimuth_deg) % 360) / self.step + .5).astype(int) % self.horizon.shape[1]
        rows = np.arange(len(self.samples)) if sample_indices is None else sample_indices
        return (np.asarray(elevation_deg) > 0) & (np.asarray(elevation_deg) > self.horizon[rows, bins])

    def exposure_at(self, when, latitude=22.28325, longitude=114.15825):
        h, a = solar_position(when, latitude, longitude)
        states = self.sunlit(h, a)
        return {s["segment_id"]: float(np.dot(states[s["start"]:s["stop"]], self.samples[s["start"]:s["stop"], 4]))
                for s in self.segments}

    def traversal_exposure(self, segment_id, entered_at, *, reversed=False, speed_m_per_min=75.,
                           latitude=22.28325, longitude=114.15825):
        if not isfinite(speed_m_per_min) or speed_m_per_min <= 0:
            raise ValueError("walking speed must be positive and finite")
        if entered_at.tzinfo is None or entered_at.utcoffset() is None:
            raise ValueError("timestamp must include a timezone")
        s = self.by_segment[segment_id]
        if s["fixed_cover_source"]:
            return 0.
        total = 0.
        for i in range(s["start"], s["stop"]):
            along = self.samples[i, 3]
            if reversed:
                along = s["length_m"] - along
            when = entered_at + timedelta(minutes=float(along / speed_m_per_min))
            h, a = solar_position(when, latitude, longitude)
            if self.sunlit(h, a, i):
                total += self.samples[i, 4]
        return float(total)
