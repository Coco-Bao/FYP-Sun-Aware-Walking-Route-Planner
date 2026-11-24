"""Portable B CLI round trip on an independently generated small FileGDB."""
import contextlib
from datetime import datetime
import hashlib
from importlib.util import find_spec
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
GIS_AVAILABLE = all(find_spec(name) is not None for name in ("geopandas", "pyogrio", "shapely", "pyproj"))


@unittest.skipUnless(GIS_AVAILABLE, "install requirements-shadow.txt for pipeline checks")
class ShadowPipelineTests(unittest.TestCase):
    def test_missing_height_policy_changes_classification_and_preserves_old_mode(self):
        import geopandas as gpd
        import pyogrio
        from shapely.geometry import Polygon
        from sunroute.shadow import load_building_index

        if "w" not in pyogrio.list_drivers().get("OpenFileGDB", ""):
            self.skipTest("OpenFileGDB write support required for synthetic input")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "buildings.gdb"
            footprint = Polygon([(4, -2), (6, -2), (6, 2), (4, 2)])
            reference = Polygon([(-100, 100), (-98, 100), (-98, 102), (-100, 102)])
            frame = gpd.GeoDataFrame(
                dict(BuildingID=[1, 2], BaseHeight=[0.0, 0.0],
                     TopHeight=[float("nan"), 30.0],
                     BuildingBlockType=["Tower", "Tower"], Status=["Active", "Active"]),
                geometry=[footprint, reference], crs=2326)
            pyogrio.write_dataframe(frame, path, layer="Building", driver="OpenFileGDB",
                                    layer_options={"TARGET_ARCGIS_VERSION": "ARCGIS_PRO_3_2_OR_LATER"})
            bounds = (0, -3, 7, 3)
            zero, zero_meta = load_building_index(path, bounds, 1.5, 45, 90, "zero")
            uncertain, uncertain_meta = load_building_index(path, bounds, 1.5, 45, 90, "uncertain")
            self.assertEqual(zero.classify((0, 0, 0), 1.5), "sunlit")
            self.assertEqual(uncertain.classify((0, 0, 0), 1.5), "uncertain")
            self.assertEqual(zero_meta["height_missing_or_invalid_polygon_parts"], 1)
            self.assertEqual(zero_meta["height_missing_or_invalid_ignored_polygon_parts"], 1)
            self.assertEqual(uncertain_meta["height_missing_or_invalid_ignored_polygon_parts"], 0)

    def test_cli_exports_matching_snapshot_samples_and_checksums(self):
        import geopandas as gpd
        import pyogrio
        from shapely.geometry import Polygon
        from sunroute.exposure_io import load_snapshot
        from sunroute.network.io import write_package
        from sunroute.network.normalize import SourceFeature, normalize
        from sunroute.network.readers import SourceData
        from sunroute.shade_map import load_shade_map
        from sunroute.shadow import main, BuildingIndex

        if "w" not in pyogrio.list_drivers().get("OpenFileGDB", ""):
            self.skipTest("OpenFileGDB write support required for synthetic input")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            building_path = root / "buildings.gdb"
            frame = gpd.GeoDataFrame(dict(BuildingID=[1], BaseHeight=[0.0], TopHeight=[10.0],
                                         BuildingBlockType=["Tower"], Status=["Active"]),
                                     geometry=[Polygon([(833950, 815995), (833955, 815995),
                                                        (833955, 816005), (833950, 816005)])], crs=2326)
            pyogrio.write_dataframe(frame, building_path, layer="Building", driver="OpenFileGDB",
                                    layer_options={"TARGET_ARCGIS_VERSION": "ARCGIS_PRO_3_2_OR_LATER"})
            features = [SourceFeature(1, (((833940.0, 816000.0, 0.0), (833956.0, 816012.0, 0.0)),),
                                      dict(PedestrianRouteID=1, Direction=0, Enabled=1, WeatherProof=2, Location=1)),
                        SourceFeature(2, (((833940.0, 816030.0, 0.0), (833956.0, 816042.0, 0.0)),),
                                      dict(PedestrianRouteID=2, Direction=0, Enabled=1, WeatherProof=2, Location=2)),
                        SourceFeature(3, (((833940.0, 816060.0, 10.0), (833956.0, 816072.0, 10.0)),),
                                      dict(PedestrianRouteID=3, Direction=0, Enabled=1, WeatherProof=1, Location=1, FeatureType=2))]
            settings = dict(bbox_wgs84=[114.154, 22.2795, 114.1625, 22.287])
            network = normalize(features, settings=settings, source_sha256="a" * 64)
            write_package(network, SourceData(features, {}, "a" * 64, {}, []), root / "network")
            output = root / "output"
            instant = "2026-10-13T10:00:00+08:00"
            with contextlib.redirect_stdout(io.StringIO()), patch.object(BuildingIndex, "classify", return_value="sunlit") as ray:
                main(["--network", str(root / "network"), "--buildings", str(building_path),
                      "--timestamp", instant, "--output", str(output)])
            self.assertEqual(ray.call_count,4)  # Only the outdoor road requires rays.
            exposure = load_snapshot(output / "exposure_snapshot.development.json",
                                     network_version=network.version,
                                     segment_ids=[s.segment_id for s in network.segments],
                                     timestamp=datetime.fromisoformat(instant))
            shade = load_shade_map(output, network, exposure)
            self.assertEqual(sum(shade["counts"].values()), 12)
            self.assertEqual(exposure.coverage()["statuses"]["computed"], 1)
            self.assertEqual(exposure.coverage()["statuses"]["confirmed_covered"], 2)
            covered = [r for r in exposure.records.values() if r.status == "confirmed_covered"]
            self.assertTrue(all(r.sun_fraction == 0 for r in covered))
            self.assertEqual({p["fixed_cover_source"] for p in shade["pieces"] if p["fixed_cover_source"]},
                             {"indoor", "covered_footbridge"})
            execution = json.loads((output / "execution.json").read_text())
            self.assertEqual(len(execution["file_sha256"]), 6)
            for name, digest in execution["file_sha256"].items():
                self.assertEqual(hashlib.sha256((output / name).read_bytes()).hexdigest(), digest)
            self.assertGreater(execution["timings_s"]["total_s"], 0)

    def test_naive_time_fails_before_loading_inputs(self):
        from sunroute.shadow import main
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
            main(["--network", "unused", "--buildings", "unused", "--timestamp", "2026-10-13T10:00:00",
                  "--output", "unused-new-output-for-validation"])
        self.assertEqual(error.exception.code, 2)
