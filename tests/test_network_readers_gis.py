"""GIS adapter tests; skipped on environments using only the shared contract."""
from importlib.util import find_spec
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from sunroute.contracts import ContractError
from sunroute.network.readers import decode_features, validate_crs
from sunroute.network.normalize import normalize

GIS_AVAILABLE = all(find_spec(name) is not None for name in ["geopandas","pyproj","shapely","pandas"])


@unittest.skipUnless(GIS_AVAILABLE,"GIS dependencies are optional for contract-only development")
class ReaderTests(unittest.TestCase):
    def test_decode_retains_oid_null_foreign_keys_and_3d_parts(self):
        import geopandas as gpd
        import pandas as pd
        from shapely.geometry import MultiLineString
        frame = gpd.GeoDataFrame({"PedestrianRouteID":[123],"Direction":[0],"Enabled":[1],
            "Location":[1],"WeatherProof":[1],"FloorID":[float("nan")],
            "CreationDate":[pd.Timestamp("2026-10-13")]},geometry=[MultiLineString([
                [(0,0,3),(3,0,7)],[(10,0,3),(10,0,8)]])],index=[99],crs=2326)
        source = decode_features(frame)[0]
        self.assertEqual(source.source_fid,99)
        self.assertIsNone(source.attributes["FloorID"])
        self.assertEqual(source.attributes["CreationDate"],"2026-10-13T00:00:00")
        prepared = normalize([source],settings={},source_sha256="a"*64)
        self.assertEqual([s.length_m for s in prepared.segments],[5,5])

    def test_accepts_explicit_compound_crs_and_rejects_unlabelled_z(self):
        from pyproj import CRS
        from pyproj.crs import CompoundCRS
        validate_crs(CompoundCRS("HK grid and HKPD",[CRS(2326),CRS(5738)]))
        with self.assertRaises(ContractError):
            validate_crs(CRS(2326))

    def test_missing_route_fields_fail_before_normalization(self):
        import geopandas as gpd
        from shapely.geometry import LineString
        frame = gpd.GeoDataFrame({"PedestrianRouteID":[123]},geometry=[LineString([(0,0,3),(3,0,7)])])
        with self.assertRaisesRegex(ContractError,"required route fields"):
            decode_features(frame)


if __name__ == "__main__":
    unittest.main()
