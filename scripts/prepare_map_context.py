"""Read-only regional building outlines for map context; does not alter routing or shade."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from sunroute.contracts import ContractError
from sunroute.network.io import load_package
from sunroute.places import chinese_place_name, english_place_name


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--network", type=Path, required=True)
    parser.add_argument("--buildings", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.output.exists() or any(p.name.lower().endswith(".gdb") for p in (args.output.resolve(), *args.output.resolve().parents)):
        raise ContractError("choose a new output file outside FileGDB")
    import pyogrio
    network = load_package(args.network)
    points = list(network.nodes.values())
    bbox = (min(p[0] for p in points)-50, min(p[1] for p in points)-50, max(p[0] for p in points)+50, max(p[1] for p in points)+50)
    frame = pyogrio.read_dataframe(args.buildings, layer="Building", bbox=bbox, columns=["BuildingID", "BuildingNameTC", "BuildingNameEN"])
    if frame.crs.to_epsg() != 2326: raise ContractError("map buildings must be EPSG:2326")
    buildings = []
    for _, row in frame.iterrows():
        shape = row.geometry.simplify(.4, preserve_topology=True)
        if shape.is_empty: continue
        polygons = [shape] if shape.geom_type == "Polygon" else list(shape.geoms)
        geometry = [[[[float(p[0]),float(p[1])] for p in ring.coords] for ring in [poly.exterior,*poly.interiors]] for poly in polygons]
        buildings.append(dict(building_id=int(row.BuildingID) if row.BuildingID is not None and str(row.BuildingID)!="nan" else None,
                              geometry_2d=geometry))
        names = [v.strip() if isinstance(v, str) else "" for v in (row.BuildingNameTC, row.BuildingNameEN)]
        if any(names):
            english = english_place_name(*names)
            buildings[-1].update(name=chinese_place_name(*names) or english, name_en=english)
    payload = dict(network_version=network.version, horizontal_crs="EPSG:2326", source="Building_Outline.gdb/Building",
                   geometry_simplification_m=.4, buildings=buildings)
    canonical = json.dumps(buildings, sort_keys=True, separators=(",", ":")).encode()
    payload["features_sha256"] = hashlib.sha256(canonical).hexdigest()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as stream: json.dump(payload, stream, ensure_ascii=False, allow_nan=False)
    print(json.dumps(dict(buildings=len(buildings), network_version=network.version)))


if __name__ == "__main__": main()
