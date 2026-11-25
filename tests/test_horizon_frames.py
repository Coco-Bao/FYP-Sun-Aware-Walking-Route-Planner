"""On-demand display/routing identity, bounded caching and HTTP timestamps."""
from datetime import datetime, timedelta, timezone
from importlib.util import find_spec
import http.client
import json
from pathlib import Path
import sys
import threading
from types import SimpleNamespace
import unittest
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src'))
GIS_AVAILABLE = all(find_spec(x) is not None for x in ('numpy', 'shapely', 'pyogrio', 'pyproj'))
if GIS_AVAILABLE:
    import numpy as np
    from sunroute.api import Application, make_server
    from sunroute.contracts import ContractError
    from sunroute.horizon import make_samples
    from sunroute.horizon_frames import HorizonFrames
    from sunroute.network.identifiers import node_id
    from sunroute.shelter import FIXED_COVER_POLICY
    from test_exposure_metrics import fixture, A, C


@unittest.skipUnless(GIS_AVAILABLE, 'install requirements-shadow.txt')
class HorizonFrameTests(unittest.TestCase):
    def setUp(self):
        self.graph=fixture()
        self.samples,self.segments=make_samples(self.graph.network)
        self.manifest={'network_version':self.graph.network.version,'full_network':True,
                       'fixed_cover_policy':FIXED_COVER_POLICY,'sample_spacing_max_3d_m':5,
                       'receiver_offset_m':1.5,'file_sha256':{'horizon.npy':'a'*64}}
        def states(h,a):
            result=(np.arange(len(self.samples))%2==int(a>180)) & (h>0)
            for s in self.segments:
                if s['fixed_cover_source']:result[s['start']:s['stop']]=False
            return result
        self.package=SimpleNamespace(manifest=self.manifest,samples=self.samples,segments=self.segments,step=1,sunlit=states)
        self.frames=HorizonFrames(self.package,self.graph.network,cache_size=2)
        self.stamp=datetime.fromisoformat('2026-10-13T12:00:00+08:00')

    def app(self):
        exposure,shade=self.frames.frame(self.stamp)
        return Application(self.graph,exposure,shade_map=shade,horizon_frames=self.frames)

    def test_display_and_route_fractions_share_the_same_states(self):
        exposure,shade=self.frames.frame(self.stamp)
        self.assertEqual(sum(shade['counts'].values()),len(self.samples))
        for s in self.segments:
            pieces=shade['pieces'][s['start']:s['stop']]
            fraction=sum(p['status']=='sunlit' for p in pieces)/len(pieces)
            self.assertEqual(exposure.records[s['segment_id']].sun_fraction,fraction)
        self.assertTrue(all(r.sun_fraction==0 for r in self.frames.frame(self.stamp.replace(hour=0))[0].records.values()))

    def test_cache_utc_identity_bound_and_lru(self):
        a=self.frames.frame(self.stamp)
        self.assertIs(self.frames.frame(self.stamp.astimezone(timezone.utc)),a)
        self.frames.frame(self.stamp+timedelta(hours=1))
        self.frames.frame(self.stamp)
        self.frames.frame(self.stamp+timedelta(hours=2))
        self.assertEqual(len(self.frames.cache),2)
        self.assertNotIn((self.stamp+timedelta(hours=1)).astimezone(timezone.utc),self.frames.cache)
        self.assertIs(self.frames.frame(self.stamp),a)

    def test_partial_wrong_samples_and_shelter_mismatch_rejected(self):
        for fault in ('partial','samples','cover'):
            m={**self.manifest};ss=[{**s} for s in self.segments];samples=self.samples.copy()
            if fault=='partial':m['full_network']=False
            if fault=='samples':samples[0,2]+=1
            if fault=='cover':ss[0]['fixed_cover_source']='indoor'
            with self.subTest(fault=fault),self.assertRaises(ContractError):
                HorizonFrames(SimpleNamespace(manifest=m,samples=samples,segments=ss),self.graph.network)

    def test_query_other_times_preserves_default_and_uses_requested_exposure(self):
        app=self.app();default=app.exposure
        for hour in (12,14):
            stamp=self.stamp.replace(hour=hour)
            code,payload=app.query(dict(network_version=self.graph.network.version,origin=node_id(A),
                                       destination=node_id(C),timestamp=stamp.isoformat(),alpha=2),compare=True)
            self.assertEqual((code,payload['status']),(200,'ok'))
            self.assertEqual(payload['baseline']['timestamp'],stamp.isoformat())
            self.assertEqual(payload['baseline']['exposure_version'],self.frames.version)
            for name in ('baseline','candidate'):
                profile=payload['route_exposure'][name]
                self.assertAlmostEqual(profile['length_m'],payload[name]['distance_m'])
                self.assertAlmostEqual(profile['totals_m']['sunlit'],payload[name]['sunlit_distance_m'])
                self.assertEqual(profile['timestamp'],stamp.isoformat())
            self.assertEqual(app.shade_at(stamp.isoformat())['timestamp'],stamp.isoformat())
        self.assertIs(app.exposure,default)
        self.assertEqual(app.map['exposure']['timestamp'],self.stamp.isoformat())
        self.assertEqual(app.map['exposure_model']['routing_time_semantics'],'snapshot')
        with self.assertRaises(ContractError):app.shade_at('2026-10-13T14:00:00')

    def test_shade_http_timestamp_and_parameter_validation(self):
        server=make_server(self.app(),0)
        server.RequestHandlerClass.log_message=lambda *args:None
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            stamp=self.stamp.replace(hour=14).isoformat()
            for path,expected in [('/api/shade?timestamp='+quote(stamp,safe=''),200),
                                  ('/api/shade?timestamp=',400),('/api/shade?timestamp=x&timestamp=y',400),
                                  ('/api/shade?timestamp=2026-10-13T14:00:00',400),('/api/shade?typo=x',400)]:
                connection=http.client.HTTPConnection('127.0.0.1',server.server_port)
                connection.request('GET',path);r=connection.getresponse();body=json.loads(r.read());connection.close()
                self.assertEqual(r.status,expected,path)
                if expected==200:self.assertEqual(body['timestamp'],stamp)
        finally:
            server.shutdown();server.server_close();thread.join(2)


if __name__=='__main__':unittest.main()
