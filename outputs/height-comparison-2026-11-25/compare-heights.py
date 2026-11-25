import json,warnings
from pathlib import Path
import numpy as np,pandas as pd,pyogrio
from shapely.geometry import box
from shapely import STRtree
import shapely
class cKDTree:
 def __init__(self, xy): self.tree=STRtree(shapely.points(np.asarray(xy)))
 def query(self, xy):
  a=np.asarray(xy); single=a.ndim==1
  if single:a=a.reshape(1,2)
  pairs,dist=self.tree.query_nearest(shapely.points(a),return_distance=True,all_matches=False)
  ix=np.empty(len(a),dtype=int); dd=np.empty(len(a));ix[pairs[0]]=pairs[1];dd[pairs[0]]=dist
  return (dd[0],ix[0]) if single else (dd,ix)
warnings.filterwarnings('ignore',message='Measured')
root=Path(__file__).resolve().parents[2]
out=root/'outputs/height-comparison-2026-11-25'
summary=json.loads((root/'data/processed/exposure-fixed-cover-2026-11-24/summary.json').read_text()); bounds=box(*summary['route_bounds_epsg2326'])
frames=[]; inventory=[]
for p in sorted((root/'data/raw/ib1000-central-2026-11-24/archives').glob('*.zip')):
 ds=f'/vsizip/{p}/{p.stem}/{p.stem}.gdb'
 d=pyogrio.read_dataframe(ds,layer='SpotHeight');d['source_sheet']=p.stem;frames.append(d)
 ci=pyogrio.read_info(ds,layer='Contour');inventory.append({'sheet':p.stem,'spot_heights':len(d),'contours':ci['features']})
spots=pd.concat(frames,ignore_index=True);spots=spots.drop_duplicates('SPOTHEIGHTID')
spots['x']=spots.geometry.x;spots['y']=spots.geometry.y;spots['geometry_z']=spots.geometry.z
spots.drop(columns='geometry').to_csv(out/'spot-heights.csv',index=False)
ground=spots[(spots.FEATURETYPE=='SHG')&(spots.SPOTHEIGHTSTATUS=='E')&np.isfinite(spots.HEIGHTVALUE)].copy().reset_index(drop=True)
ground_geoms=ground.geometry.to_numpy();gtree=STRtree(ground_geoms); kd=cKDTree(ground[['x','y']])
def stat(x):
 x=np.asarray(x,dtype=float);x=x[np.isfinite(x)]
 if not len(x):return {'n':0}
 return {'n':len(x),'min':float(x.min()),'p05':float(np.quantile(x,.05)),'p25':float(np.quantile(x,.25)),'median':float(np.median(x)),'p75':float(np.quantile(x,.75)),'p95':float(np.quantile(x,.95)),'max':float(x.max()),'within_2m':int((abs(x)<=2).sum()),'within_5m':int((abs(x)<=5).sum()),'above_5m':int((x>5).sum()),'above_10m':int((x>10).sum()),'below_minus5m':int((x< -5).sum())}
b=pyogrio.read_dataframe(root.parent/'Building_Outline.gdb',layer='Building',bbox=bounds.bounds,columns=['BuildingID','BuildingNameEN','BuildingNameTC','BaseHeight','TopHeight','BuildingBlockType']);b=b[b.geometry.intersects(bounds)].reset_index(drop=True)
rows=[]
for v in b.itertuples():
 geom=v.geometry
 inds=gtree.query(geom,predicate='dwithin',distance=30)
 # Restrict reference points to exterior or boundary of this footprint.
 inds=[int(i) for i in inds if not geom.contains(ground_geoms[i])]
 row={k:getattr(v,k) for k in ['BuildingID','BuildingNameEN','BuildingNameTC','BaseHeight','TopHeight','BuildingBlockType']}
 row['ground_count_30m']=len(inds)
 if inds:
  ds=np.array([geom.distance(ground_geoms[i]) for i in inds]);i=inds[int(ds.argmin())];s=ground.iloc[i]
  row.update(ground_id=int(s.SPOTHEIGHTID),ground_distance_m=float(ds.min()),ground_height_m=float(s.HEIGHTVALUE),base_minus_ground_m=float(v.BaseHeight-s.HEIGHTVALUE),ground_min_30m=float(ground.iloc[inds].HEIGHTVALUE.min()),ground_max_30m=float(ground.iloc[inds].HEIGHTVALUE.max()),ground_spread_30m=float(ground.iloc[inds].HEIGHTVALUE.max()-ground.iloc[inds].HEIGHTVALUE.min()))
 rows.append(row)
bc=pd.DataFrame(rows);bc.to_csv(out/'building-ground-comparison.csv',index=False)
attrs=json.loads((root/'data/processed/network-2026-10-16/source_attributes.json').read_text())['routes']
net=json.loads((root/'data/processed/network-2026-10-16/network.json').read_text())['network'];prov=json.loads((root/'data/processed/network-2026-10-16/provenance.json').read_text())['segments']; segs={s['segment_id']:s for s in net['segments']}
sm=pd.read_csv(root/'data/processed/exposure-fixed-cover-2026-11-24/samples.csv')
def group(sid):
 if prov.get(sid,{}).get('operation') in ['numerical_endpoint_link','reviewed_endpoint_link']:return 'derived_connector'
 a=attrs.get(str(segs[sid]['source_route_id']),{})
 if a.get('Location')==2:return 'indoor'
 if a.get('FeatureType')==2:return 'footbridge'
 if a.get('FeatureType')==1 and a.get('Location')==1 and a.get('Enabled')==1:return 'outdoor_ordinary'
 return 'other'
sm['route_group']=sm.segment_id.map(group)
dist,ix=kd.query(sm[['x','y']]);sm['ground_distance_m']=dist;sm['ground_id']=ground.iloc[ix].SPOTHEIGHTID.to_numpy();sm['ground_height_m']=ground.iloc[ix].HEIGHTVALUE.to_numpy();sm['route_minus_ground_m']=sm.route_z_m-sm.ground_height_m;sm['receiver_minus_ground_m']=sm.receiver_z_m-sm.ground_height_m
# Nearest building footprint to each actual receiver sample; classify geometric relation, not visibility.
btree=STRtree(b.geometry.to_numpy());pairs,bd=btree.query_nearest(__import__('shapely').points(sm.x,sm.y),return_distance=True,all_matches=False);bi=np.full(len(sm),-1);bi[pairs[0]]=pairs[1];sm['nearest_building_id']=b.iloc[bi].BuildingID.to_numpy();sm['building_distance_m']=bd;sm['building_base_m']=b.iloc[bi].BaseHeight.to_numpy();sm['base_minus_receiver_m']=sm.building_base_m-sm.receiver_z_m
sm.to_csv(out/'receiver-ground-building-comparison.csv',index=False)
result={'method':{'ground_reference':'existing SHG HEIGHTVALUE, not geometry Z; building references outside own footprint, nearest within 30m; receivers nearest SHG in XY','building_datum':'not independently verified; numerical comparison assumes compatible metres/HKPD','no_surface_interpolated':True},'inventory':inventory,'unique_spot_types':spots.FEATURETYPE.value_counts().to_dict(),'ground_in_network_bounds':int(ground.geometry.intersects(bounds).sum()),'ground_height_in_bounds':stat(ground.loc[ground.geometry.intersects(bounds),'HEIGHTVALUE']),'buildings':{'total':len(b),'base_valid':int(np.isfinite(b.BaseHeight).sum()),'nearest_ground':{}},'receivers':{'total':len(sm),'group_counts':sm.route_group.value_counts().to_dict(),'by_group':{}},'nearest_building_base_vs_receiver':{}}
for rad in [10,20,30]:
 d=bc[(bc.ground_distance_m<=rad)&np.isfinite(bc.BaseHeight)]
 result['buildings']['nearest_ground'][str(rad)]={'all':stat(d.base_minus_ground_m),'by_type':{str(k):stat(v.base_minus_ground_m) for k,v in d.groupby('BuildingBlockType')},'local_ground_spread':stat(d.ground_spread_30m)}
for k,g in sm.groupby('route_group'):
 result['receivers']['by_group'][k]={'route_z':stat(g.route_z_m),'receiver_z':stat(g.receiver_z_m),'nearest_ground':{str(rad):{'route_minus_ground':stat(g.loc[g.ground_distance_m<=rad,'route_minus_ground_m']),'receiver_minus_ground':stat(g.loc[g.ground_distance_m<=rad,'receiver_minus_ground_m'])} for rad in [5,10,20,30]}}
for k,g in sm.groupby('route_group'):
 d=g[(g.building_distance_m<=30)&np.isfinite(g.building_base_m)]
 result['nearest_building_base_vs_receiver'][k]=stat(d.base_minus_receiver_m)
result['building_examples']=bc[(bc.ground_distance_m<=10)&np.isfinite(bc.BaseHeight)].sort_values('base_minus_ground_m',ascending=False).head(12).to_dict('records')
result['building_negative_examples']=bc[(bc.ground_distance_m<=10)&np.isfinite(bc.BaseHeight)].sort_values('base_minus_ground_m').head(8).to_dict('records')
# Matched triplets: building, its external SHG, and closest outdoor ordinary receiver to that SHG.
od=sm[sm.route_group=='outdoor_ordinary'].reset_index(drop=True);okd=cKDTree(od[['x','y']]);tr=[]
for row in bc[(bc.ground_distance_m<=10)&np.isfinite(bc.BaseHeight)].to_dict('records'):
 gp=ground[ground.SPOTHEIGHTID==row['ground_id']].iloc[0];dd,j=okd.query([gp.x,gp.y]);ss=od.iloc[j]
 if dd<=10:
  row.update(receiver_segment_id=ss.segment_id,receiver_sample_index=int(ss.sample_index),ground_to_receiver_xy_m=float(dd),route_z_m=float(ss.route_z_m),receiver_z_m=float(ss.receiver_z_m),route_minus_ground_m=float(ss.route_z_m-gp.HEIGHTVALUE),base_minus_receiver_m=float(row['BaseHeight']-ss.receiver_z_m));tr.append(row)
trip=pd.DataFrame(tr);trip.to_csv(out/'matched-triplets.csv',index=False)
result['matched_triplets']={'n':len(trip),'base_minus_ground':stat(trip.base_minus_ground_m),'route_minus_ground':stat(trip.route_minus_ground_m),'base_minus_receiver':stat(trip.base_minus_receiver_m),'examples':trip.sort_values('base_minus_ground_m',ascending=False).head(10).to_dict('records')}
(out/'summary.json').write_text(json.dumps(result,ensure_ascii=False,indent=2,default=str))
print(json.dumps({k:v for k,v in result.items() if k not in ['receivers','inventory','building_examples','building_negative_examples','matched_triplets']},ensure_ascii=False,indent=2))
print('RECEIVERS',json.dumps(result['receivers'],ensure_ascii=False))
print('TRIPLETS',json.dumps(result['matched_triplets'],ensure_ascii=False))
print('NEGATIVE',json.dumps(result['building_negative_examples'],ensure_ascii=False))
