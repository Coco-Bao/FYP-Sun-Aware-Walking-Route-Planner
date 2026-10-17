"""Geometry checks for the route-height shadow pilot."""

import unittest
from importlib.util import find_spec
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
GIS_AVAILABLE = all(find_spec(name) is not None for name in ("shapely", "pyogrio", "pyproj"))

if GIS_AVAILABLE:
    from shapely.geometry import Polygon
    from shapely.strtree import STRtree
    from sunroute.shadow import BuildingIndex, interpolate_3d, solar_position


@unittest.skipUnless(GIS_AVAILABLE, "install requirements-shadow.txt for shadow geometry tests")
class RouteHeightShadowTests(unittest.TestCase):
    def test_same_xy_different_route_heights(self):
        footprint = Polygon([(4, -2), (6, -2), (6, 2), (4, 2)])
        model = BuildingIndex([footprint], [(0, 10)], [], STRtree([footprint]), None,
                              10, 20, 45, 90)
        self.assertEqual(model.classify((0, 0, 0), 1.5), "shaded")
        self.assertEqual(model.classify((0, 0, 12), 1.5), "sunlit")

    def test_elevated_base_does_not_block_ray_below_it(self):
        footprint = Polygon([(4, -2), (6, -2), (6, 2), (4, 2)])
        model = BuildingIndex([footprint], [(20, 30)], [], STRtree([footprint]), None,
                              30, 40, 20, 90)
        self.assertEqual(model.classify((0, 0, 0), 1.5), "sunlit")

    def test_unknown_height_is_reported(self):
        footprint = Polygon([(4, -2), (6, -2), (6, 2), (4, 2)])
        model = BuildingIndex([], [], [footprint], None, STRtree([footprint]),
                              0, 30, 45, 90)
        self.assertEqual(model.classify((0, 0, 0), 1.5), "uncertain")

    def test_interpolation_on_closed_polyline_uses_correct_leg(self):
        points = ((0, 0, 0), (10, 0, 0), (10, 10, 0), (0, 0, 0))
        self.assertEqual(interpolate_3d(points, 15), (10, 5, 0))

    def test_solar_position_is_daylight_and_southeast_at_ten(self):
        from datetime import datetime
        altitude, azimuth = solar_position(datetime.fromisoformat("2026-10-13T10:00:00+08:00"),
                                           22.28325, 114.15825)
        self.assertTrue(46 < altitude < 47)
        self.assertTrue(129 < azimuth < 130)


if __name__ == "__main__":
    unittest.main()
