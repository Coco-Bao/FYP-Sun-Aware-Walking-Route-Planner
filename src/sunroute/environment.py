"""Prepare display-only environment geometry from official iB1000 data."""
import hashlib
import json
from pathlib import Path

from .contracts import ContractError


def feature_digest(features):
    return hashlib.sha256(json.dumps(features, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def prepare_environment(network, source, *, buffer_m=500):
    import pyogrio
    from shapely import force_2d, make_valid, unary_union
    from shapely.geometry import box

    points = list(network.nodes.values())
    bounds = [min(p[0] for p in points)-buffer_m, min(p[1] for p in points)-buffer_m,
              max(p[0] for p in points)+buffer_m, max(p[1] for p in points)+buffer_m]
    region = box(*bounds)
    rules = [
        ("Site", "SITECODE", "SITEID", {"PAR": "park", "PRO": "promenade", "OSQ": "square", "PIE": "pier"}),
        ("HydroPolygon", "HYDROPOLYGONTYPE", "HYDROPOLYGONID", {"PON": "water", "RIV": "water", "NUL": "water"}),
        ("Shoreline", "SHORELINETYPE", "SHORELINEID", {"SWA": "shoreline", "HWM": "shoreline"}),
    ]
    features = []
    def parts(geometry, wanted):
        if geometry.geom_type == wanted:
            return [geometry]
        return [part for child in getattr(geometry, "geoms", []) for part in parts(child, wanted)]

    for layer, code_field, id_field, mapping in rules:
        frame = pyogrio.read_dataframe(source, layer=layer, bbox=tuple(bounds))
        if frame.crs.to_epsg() != 2326:
            raise ContractError("environment source must be EPSG:2326")
        frame = frame[(frame.STATUS == "E") & frame[code_field].isin(mapping)]
        for (source_id, code), rows in frame.groupby([id_field, code_field], sort=True):
            geometry = unary_union([make_valid(force_2d(g)) for g in rows.geometry]).intersection(region)
            geometry = geometry.simplify(.2, preserve_topology=True)
            line = mapping[code] == "shoreline"
            shapes = parts(geometry, "LineString" if line else "Polygon")
            shapes = [g for g in shapes if not g.is_empty and (g.length if line else g.area) > 0]
            if not shapes:
                continue
            coords = ([[list(p) for p in g.coords] for g in shapes] if line else
                      [[[list(p) for p in ring.coords] for ring in [g.exterior, *g.interiors]] for g in shapes])
            names = {key: " / ".join(sorted({v.strip() for v in rows.get(column, []) if isinstance(v, str) and v.strip()}))
                     for key, column in (("name", "name_tc"), ("name_en", "name_en"))}
            features.append(dict(feature_id=f"{layer}:{int(source_id)}:{code}", kind=mapping[code],
                                 source_layer=layer, source_id=int(source_id), source_code=code,
                                 geometry_type="MultiLineString" if line else "MultiPolygon", geometry_2d=coords, **names))
    return dict(environment_schema_version="1.0", network_version=network.version, horizontal_crs="EPSG:2326",
                source="Lands Department iB1000", source_sha256=hashlib.sha256(Path(source).read_bytes()).hexdigest(),
                attribution="© The Government of the Hong Kong SAR", bounds_epsg2326=bounds,
                geometry_simplification_m=.2, features=features, features_sha256=feature_digest(features))


def load_environment(path, network_version):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if (data.get("environment_schema_version") != "1.0" or data.get("network_version") != network_version
            or data.get("horizontal_crs") != "EPSG:2326"):
        raise ContractError("environment context schema, network version or CRS mismatch")
    if data.get("features_sha256") != feature_digest(data["features"]):
        raise ContractError("environment context checksum mismatch")
    return data
