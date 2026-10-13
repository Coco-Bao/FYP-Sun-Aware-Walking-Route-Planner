"""Read-only FileGDB adapter; GIS dependencies are loaded only when used."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
import hashlib
import json
import math
from pathlib import Path

from ..config import PrepareConfig
from ..contracts import ContractError
from .normalize import SourceFeature

RELATED = {"AccessTime": ("AccessTimeID", ["AccessTimeID"]),
           "AccessTimeDetails": ("AccessTimeID", ["AccessTimeID"]),
           "PedRouteRelFloorPoly": ("FloorID", ["FloorID"]),
           "PedRouteRelBldgPoly": ("BuildingID", ["BuildingID_1", "BuildingID_2"]),
           "PedRouteRelSitePoly": ("SiteID", ["SiteID"]),
           "PedRouteRelTerminalPoly": ("TerminalID", ["TerminalID"])}


@dataclass
class SourceData:
    features: list[SourceFeature]
    related_tables: dict[str, list[dict]]
    source_sha256: str
    metadata: dict
    issues: list[dict]


def fingerprint_database(path: Path) -> str:
    files = sorted([*path.glob("*.gdbtable"), *path.glob("*.gdbtablx")])
    if not files:
        raise ContractError(f"no FileGDB tables found at {path}")
    digest = hashlib.sha256()
    for file in files:
        digest.update(file.name.encode("utf-8"))
        digest.update(file.stat().st_size.to_bytes(8, "little"))
        with file.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024*1024), b""):
                digest.update(chunk)
    return digest.hexdigest()


def json_scalar(value):
    # pandas missing values and NumPy scalars occur in OGR attributes.
    import pandas as pd
    if pd.isna(value):
        return None
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, float) and not math.isfinite(value):
        raise ContractError("infinite source attribute")
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    raise ContractError(f"unsupported source attribute type: {type(value).__name__}")


def validate_crs(crs) -> None:
    horizontal = crs.sub_crs_list[0] if crs.is_compound else crs
    vertical = crs.sub_crs_list[1] if crs.is_compound and len(crs.sub_crs_list) == 2 else None
    if horizontal.to_epsg() != 2326 or vertical is None or vertical.to_epsg() != 5738:
        raise ContractError("source requires EPSG:2326 XY and explicit EPSG:5738 HKPD Z")


def decode_features(frame) -> list[SourceFeature]:
    required = {"PedestrianRouteID", "Direction", "Enabled", "WeatherProof", "Location"}
    if missing := required - set(frame.columns):
        raise ContractError(f"missing required route fields: {sorted(missing)}")
    result = []
    geometry_column = frame.geometry.name
    for fid, row in frame.iterrows():
        attributes = {name: json_scalar(value) for name, value in row.items() if name != geometry_column}
        route_id = attributes["PedestrianRouteID"]
        geometry = row[geometry_column]
        if geometry is None or geometry.is_empty or geometry.geom_type not in {"LineString", "MultiLineString"}:
            raise ContractError(f"route {route_id}: expected nonempty line geometry")
        parts = geometry.geoms if geometry.geom_type == "MultiLineString" else [geometry]
        # GEOS validity is 2D; a truly vertical XYZ line can be valid for walking
        # even if its XY projection is degenerate. normalize() checks 3D length.
        coordinates = tuple(tuple(tuple(point) for point in part.coords) for part in parts)
        result.append(SourceFeature(route_id, coordinates, attributes, int(fid)))
    return result


def read_source(config: PrepareConfig, data_root: Path) -> SourceData:
    try:
        import geopandas as gpd
        import pyogrio
        from pyproj import CRS
        from shapely.geometry import box
    except ImportError as error:
        raise ContractError("install GIS dependencies: python -m pip install -r requirements-network.txt") from error
    path = config.source_path(data_root)
    if not path.is_dir():
        raise ContractError(f"source database not found: {path}")
    before = fingerprint_database(path)
    layers = {str(name) for name, _ in pyogrio.list_layers(path)}
    if config.route_layer not in layers:
        raise ContractError(f"missing route layer: {config.route_layer}")
    info = pyogrio.read_info(path, layer=config.route_layer)
    if not info["crs"]:
        raise ContractError("source CRS is missing")
    crs = CRS.from_user_input(info["crs"])
    validate_crs(crs)
    core = gpd.GeoSeries([box(*config.bbox_wgs84)], crs=4326).to_crs(2326).iloc[0]
    area = core.buffer(config.routing_buffer_m) if config.routing_buffer_m else core
    frame = pyogrio.read_dataframe(path, layer=config.route_layer, bbox=tuple(area.bounds), fid_as_index=True)
    # Spatial indexes select by bounds; retain only actual geometry intersections.
    frame = frame[frame.geometry.intersects(area)]
    features = decode_features(frame)
    tables, issues = {}, []
    for name, (key, route_fields) in RELATED.items():
        wanted = {feature.attributes[field] for feature in features for field in route_fields
                  if feature.attributes.get(field) is not None}
        for value in wanted:
            if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value) or value != int(value):
                raise ContractError(f"invalid foreign key in {route_fields}: {value!r}")
        if name not in layers:
            tables[name] = []
            if wanted:
                issues.append({"code": "related_table_missing", "table": name, "reference_count": len(wanted)})
            continue
        table = pyogrio.read_dataframe(path, layer=name)
        if key not in table:
            raise ContractError(f"{name} is missing key field {key}")
        table = table[table[key].isin(wanted)]
        tables[name] = [{field: json_scalar(value) for field, value in row.items()}
                        for _, row in table.iterrows()]
        tables[name].sort(key=lambda row: json.dumps(row, sort_keys=True, ensure_ascii=False))
        present = {row[key] for row in tables[name]}
        if missing := wanted - present:
            issues.append({"code": "related_reference_missing", "table": name, "ids": sorted(missing)})
    if fingerprint_database(path) != before:
        raise ContractError("source database changed during reading; retry with a stable snapshot")
    return SourceData(features, tables, before,
                      {"source_crs_wkt": crs.to_wkt(), "selected_route_count": len(features),
                       "selection_bounds_hk1980": list(area.bounds), "driver": info["driver"],
                       "reader_versions": {"pyogrio": pyogrio.__version__, "gdal": pyogrio.__gdal_version_string__}}, issues)
