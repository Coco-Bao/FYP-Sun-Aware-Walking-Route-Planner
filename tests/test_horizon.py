"""Geometry, package binding and moving-receiver checks for horizon profiles."""
from datetime import datetime
from importlib.util import find_spec
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
GIS_AVAILABLE = all(find_spec(name) is not None for name in ('numpy', 'shapely', 'pyogrio', 'pyproj'))
if GIS_AVAILABLE:
    import numpy as np
    from shapely.geometry import Polygon, box
    from sunroute.horizon import (MODEL_VERSION, HorizonPackage, TopHeightIndex,
                                  directions, ray_box_intervals, sha256_file)


@unittest.skipUnless(GIS_AVAILABLE, 'install requirements-shadow.txt for horizon tests')
class HorizonGeometryTests(unittest.TestCase):
    def test_known_wall_and_receiver_above_roof(self):
        index = TopHeightIndex([box(10, -5, 20, 5)], [10])
        np.testing.assert_allclose(index.profile((0, 0, 0), [0, 90, 180, 270]), [0, 45, 0, 0])
        np.testing.assert_equal(index.profile((0, 0, 12), [0, 90, 180, 270]), 0)

    def test_inside_solid_and_courtyard(self):
        p = Polygon([(-10, -10), (10, -10), (10, 10), (-10, 10)],
                    [[(-2, -2), (-2, 2), (2, 2), (2, -2)]])
        index = TopHeightIndex([p], [10])
        np.testing.assert_allclose(index.profile((5, 0, 0), [0, 90, 180, 270]), 90)
        np.testing.assert_allclose(index.profile((0, 0, 0), [0, 90, 180, 270]), np.degrees(np.arctan(5)))

    def test_far_tall_building_is_not_distance_truncated(self):
        index = TopHeightIndex([box(10, -1, 11, 1), box(10000, -100, 10010, 100)], [1, 2000], 100)
        self.assertAlmostEqual(index.profile((0, 0, 0), [90])[0], np.degrees(np.arctan(.2)))

    def test_cell_pruning_matches_unpruned_geometry(self):
        rng = np.random.default_rng(4)
        shapes, tops = [], []
        for x, y, w, h, top in rng.uniform([0, 0, 1, 1, 2], [1000, 1000, 80, 80, 300], (120, 5)):
            shapes.append(box(x, y, x+w, y+h));tops.append(top)
        index = TopHeightIndex(shapes, tops, 100)
        az = np.r_[np.arange(0, 360, 7), 90, 180, 270]
        for p in [(500, 500, 1.5), (200, 100, 50), (-10, -10, 0), (100, 100, 400)]:
            np.testing.assert_allclose(index.profile(p, az), index.reference_profile(p, az), atol=1e-9)

    def test_parallel_ray_outside_and_inside_box(self):
        near, far = ray_box_intervals((0, 0), directions(90), np.array([[10, -5, 20, 5]]))
        self.assertEqual(near[0, 1], 10)
        self.assertEqual(far[0, 1], 20)
        self.assertFalse(far[0, 0] >= near[0, 0])

    def test_tangent_does_not_add_positive_length_occlusion(self):
        p = Polygon([(10, 0), (20, 10), (20, 20)])
        index = TopHeightIndex([p], [10])
        self.assertEqual(index.profile((0, 0, 0), [90])[0], 0)

    def test_invalid_steps_and_empty_buildings(self):
        for step in [0, float('nan'), 7, 1000]:
            with self.assertRaises(ValueError):directions(step)
        np.testing.assert_equal(TopHeightIndex([], []).profile((0, 0, 0), [0, 90]), 0)


@unittest.skipUnless(GIS_AVAILABLE, 'install requirements-shadow.txt for horizon tests')
class HorizonPackageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name)
        np.save(self.path/'samples.npy', np.array([[0, 0, 1.5, 37.5, 75], [100, 0, 1.5, 112.5, 75.]]))
        profiles = np.zeros((2, 360), dtype=np.float32)
        profiles[0, 0] = 40; profiles[1] = 90
        np.save(self.path/'horizon.npy', profiles)
        (self.path/'segments.json').write_text(json.dumps([{'segment_id': 's', 'length_m':150,
                                                          'start':0, 'stop':2, 'fixed_cover_source':None}]))
        self.manifest = {'model_version':MODEL_VERSION,'complete':True,'network_version':'net-test',
                         'azimuth_step_deg':1,'sample_count':2,'file_sha256':{}}
        self.write_manifest()

    def tearDown(self):self.temp.cleanup()

    def write_manifest(self):
        self.manifest['file_sha256']={n:sha256_file(self.path/n) for n in ['samples.npy','horizon.npy','segments.json']}
        (self.path/'manifest.json').write_text(json.dumps(self.manifest))

    def test_circular_nearest_and_night(self):
        p=HorizonPackage(self.path,'net-test')
        self.assertFalse(p.sunlit(30,359.8,0))
        self.assertFalse(p.sunlit(40,0,0))
        self.assertTrue(p.sunlit(30,359.4,0))
        self.assertFalse(p.sunlit(0,90,0))
        self.assertFalse(p.sunlit(-20,90,0))
        self.assertFalse(p.sunlit(90,90,1))

    def test_binding_checksum_and_partial_rejected(self):
        with self.assertRaisesRegex(ValueError,'version mismatch'):HorizonPackage(self.path,'other')
        with (self.path/'samples.npy').open('ab') as f:f.write(b'changed')
        with self.assertRaisesRegex(ValueError,'checksum'):HorizonPackage(self.path)
        self.manifest['complete']=False;self.write_manifest()
        with self.assertRaisesRegex(ValueError,'incomplete'):HorizonPackage(self.path)

    def test_reversed_traversal_uses_sample_arrival_times(self):
        p=HorizonPackage(self.path)
        t=datetime.fromisoformat('2026-10-13T10:00:00+08:00')
        with patch('sunroute.horizon.solar_position', side_effect=lambda t,*args:(20 if t.minute>=1 else 0,90)):
            self.assertEqual(p.traversal_exposure('s',t),0)
            self.assertEqual(p.traversal_exposure('s',t,reversed=True),75)
        with self.assertRaises(ValueError):p.traversal_exposure('s',t,speed_m_per_min=0)
        with self.assertRaises(ValueError):p.traversal_exposure('s',t.replace(tzinfo=None))

    def test_corrupt_range_and_nonfinite_angles_rejected(self):
        a=np.load(self.path/'horizon.npy');a[0,0]=np.nan;np.save(self.path/'horizon.npy',a);self.write_manifest()
        with self.assertRaisesRegex(ValueError,'angles'):HorizonPackage(self.path)

    def test_overlapping_or_incomplete_sample_ranges_rejected(self):
        ss=json.loads((self.path/'segments.json').read_text());ss[0]['start']=1
        (self.path/'segments.json').write_text(json.dumps(ss));self.write_manifest()
        with self.assertRaisesRegex(ValueError,'ranges'):HorizonPackage(self.path)

    def test_night_snapshot_and_fixed_cover_traversal(self):
        p=HorizonPackage(self.path)
        self.assertEqual(p.exposure_at(datetime.fromisoformat('2026-10-13T00:00:00+08:00')),{'s':0.})
        p.by_segment['s']['fixed_cover_source']='indoor'
        self.assertEqual(p.traversal_exposure('s',datetime.fromisoformat('2026-10-13T12:00:00+08:00')),0.)


if __name__ == '__main__':unittest.main()
