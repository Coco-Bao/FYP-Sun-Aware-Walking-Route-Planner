"""Environment extraction preserves real geometry and excludes unsuitable categories."""
import json
from importlib.util import find_spec
from pathlib import Path
from types import SimpleNamespace
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from sunroute.environment import prepare_environment, load_environment


@unittest.skipUnless(all(find_spec(m) for m in ("pyogrio", "shapely", "geopandas")), "GIS dependencies required")
class EnvironmentTests(unittest.TestCase):
    def test_source_selection_merging_holes_and_version_binding(self):
        import geopandas as gpd
        import pyogrio
        from shapely.geometry import Polygon, LineString
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); source = root / "source.gpkg"
            park = Polygon([(0,0),(10,0),(10,10),(0,10)], holes=[[(2,2),(4,2),(4,4),(2,4)]])
            adjacent = Polygon([(10,0),(20,0),(20,10),(10,10)])
            far = Polygon([(1000,1000),(1001,1000),(1001,1001),(1000,1001)])
            sites = gpd.GeoDataFrame(dict(SITEID=[1,1,2,3,4], SITECODE=["PAR","PAR","PLA","PAR","PAR"],
                                          STATUS=["E","E","E","P","E"], name_tc=["花園"]*5),
                                    geometry=[park,adjacent,park,park,far], crs=2326)
            hydro = gpd.GeoDataFrame(dict(HYDROPOLYGONID=[10,11], HYDROPOLYGONTYPE=["PON","CUL"], STATUS=["E","E"]),
                                    geometry=[park,adjacent], crs=2326)
            shore = gpd.GeoDataFrame(dict(SHORELINEID=[20], SHORELINETYPE=["SWA"], STATUS=["E"]),
                                    geometry=[LineString([(0,0),(20,0)])], crs=2326)
            for layer,frame in [("Site",sites),("HydroPolygon",hydro),("Shoreline",shore)]:
                pyogrio.write_dataframe(frame,source,layer=layer,driver="GPKG")
            network = SimpleNamespace(version="net-test",nodes={"a":(0,0,0),"b":(20,20,0)})
            result = prepare_environment(network,source)
            self.assertEqual(sorted(f["kind"] for f in result["features"]),["park","shoreline","water"])
            garden = next(f for f in result["features"] if f["kind"]=="park")
            self.assertEqual(len(garden["geometry_2d"]),1)
            self.assertEqual(len(garden["geometry_2d"][0]),2)  # Courtyard hole survives.
            rings = garden["geometry_2d"][0]
            self.assertEqual(Polygon(rings[0],rings[1:]).area,196)
            path = root / "environment.json";path.write_text(json.dumps(result))
            self.assertEqual(load_environment(path,"net-test"),result)
            with self.assertRaisesRegex(ValueError,"mismatch"):load_environment(path,"other")
            result["features"][0]["kind"]="water";path.write_text(json.dumps(result))
            with self.assertRaisesRegex(ValueError,"checksum"):load_environment(path,"net-test")
