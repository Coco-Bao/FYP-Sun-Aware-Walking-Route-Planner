from dataclasses import replace
from datetime import datetime
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from sunroute.contracts import ContractError, ExposureRecord
from sunroute.exposure_io import ExposureSnapshot
from sunroute.network.graph import DirectedMultiGraph
from sunroute.network.identifiers import node_id
from sunroute.network.normalize import SourceFeature, normalize
from sunroute.route_profile import route_profiles
from sunroute.routing.service import RoutingRequest, RoutingService


class RouteProfileTests(unittest.TestCase):
    def setUp(self):
        self.a,self.b,self.c=(0.,0.,0.),(3.,0.,4.),(3.,4.,4.)
        attrs={'Enabled':1,'Direction':0,'WeatherProof':2,'Location':1}
        features=[SourceFeature(1,((self.a,self.b),),{**attrs,'PedestrianRouteID':1},1),
                  SourceFeature(2,((self.b,self.c),),{**attrs,'Location':2,'PedestrianRouteID':2},2)]
        n=normalize(features,settings={},source_sha256='a'*64);self.graph=DirectedMultiGraph(n,{})
        self.stamp=datetime.fromisoformat('2026-10-13T10:00:00+08:00')
        records={s.segment_id:ExposureRecord(n.version,'test-v1',s.segment_id,self.stamp,
                 'confirmed_covered' if s.source_route_id==2 else 'computed',0 if s.source_route_id==2 else .5) for s in n.segments}
        self.exposure=ExposureSnapshot(n.version,'test-v1',self.stamp,records,frozenset(records))
        self.service=RoutingService(self.graph,exposure_provider=self.exposure)
        pieces=[]
        for s in n.segments:
            if s.source_route_id==1:
                pieces.extend([dict(segment_id=s.segment_id,status='sunlit',geometry_2d=[[0,0],[1.5,0]]),
                               dict(segment_id=s.segment_id,status='shaded',geometry_2d=[[1.5,0],[3,0]])])
            else:
                pieces.extend([dict(segment_id=s.segment_id,status='shaded',fixed_cover_source='indoor',geometry_2d=[[3,0],[3,2]]),
                               dict(segment_id=s.segment_id,status='shaded',fixed_cover_source='indoor',geometry_2d=[[3,2],[3,4]])])
        self.shade=dict(network_version=n.version,exposure_version='test-v1',timestamp=self.stamp.isoformat(),pieces=pieces)

    def route(self,a,b):
        r=self.service.route(RoutingRequest(self.graph.network.version,node_id(a),node_id(b),self.stamp))
        self.assertEqual(r.status,'ok');return r

    def profile(self,r):return route_profiles({'route':r},self.graph,self.shade)['route']

    def test_three_dimensional_length_and_separate_shelter(self):
        p=self.profile(self.route(self.a,self.c))
        self.assertEqual(p['length_m'],9) # Planar length is only 7 m.
        self.assertEqual(p['totals_m'],dict(sunlit=2.5,shaded=2.5,sheltered=4))
        self.assertEqual([x['from_m'] for x in p['pieces']],[0,2.5,5,7])
        self.assertEqual([x['to_m'] for x in p['pieces']],[2.5,5,7,9])

    def test_reverse_walking_order_and_geometry(self):
        p=self.profile(self.route(self.c,self.a))
        self.assertEqual([x['kind'] for x in p['pieces']],['sheltered','sheltered','shaded','sunlit'])
        self.assertEqual(p['pieces'][0]['geometry_2d'],[[3,4],[3,2]])
        self.assertEqual(p['pieces'][-1]['geometry_2d'],[[1.5,0],[0,0]])
        self.assertEqual(p['pieces'][-1]['to_m'],9)

    def test_wrong_time_version_missing_samples_or_metrics_rejected(self):
        r=self.route(self.a,self.c)
        for changes in [dict(timestamp='2026-10-13T12:00:00+08:00'),dict(exposure_version='other'),dict(pieces=[])]:
            with self.subTest(changes=changes),self.assertRaises(ContractError):
                route_profiles({'route':r},self.graph,{**self.shade,**changes})
        with self.assertRaises(ContractError):self.profile(replace(r,sunlit_distance_m=3))

    def test_empty_route_does_not_invent_an_exposure_bar(self):
        self.assertIsNone(self.profile(self.route(self.a,self.a)))


if __name__=='__main__':unittest.main()
