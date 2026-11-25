from pathlib import Path
exec((Path(__file__).parent/'compare-heights.py').read_text().split('rows=[]')[0])
from shapely import union_all,make_valid
bc=pd.read_csv(out/'building-ground-comparison.csv'); tree=STRtree(b.geometry.to_numpy()); rows=[]
for rec in bc[(bc.ground_distance_m<=10)&(bc.base_minus_ground_m>5)].to_dict('records'):
 i=int(b.index[b.BuildingID==rec['BuildingID']][0]);v=b.iloc[i];g=make_valid(v.geometry); lower=[];supports=[]
 for j in tree.query(g):
  if j==i:continue
  w=b.iloc[j]
  if not(np.isfinite(w.BaseHeight) and np.isfinite(w.TopHeight)):continue
  area=g.intersection(make_valid(w.geometry)).area
  if area>1e-4 and w.BaseHeight<v.BaseHeight-.1:
   lower.append({'id':int(w.BuildingID),'type':w.BuildingBlockType,'base':float(w.BaseHeight),'top':float(w.TopHeight),'tower_footprint_overlap_fraction':area/g.area})
   if w.BaseHeight<=rec['ground_height_m']+2 and w.TopHeight>=v.BaseHeight-.5:supports.append(make_valid(w.geometry))
 rec['lower_overlapping_records']=lower
 rec['ground_to_tower_supported_area_fraction']=g.intersection(union_all(supports)).area/g.area if supports else 0
 rows.append(rec)
(out/'tower-lower-solids.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2))
print('CANDIDATES',len(rows),'ANY_LOWER',sum(bool(x['lower_overlapping_records']) for x in rows),'SUPPORT_GT_90PCT',sum(x['ground_to_tower_supported_area_fraction']>.9 for x in rows))
for x in sorted(rows,key=lambda x:-x['base_minus_ground_m'])[:14]:print(json.dumps(x,ensure_ascii=False))

summary_path=out/'summary.json'
summary_data=json.loads(summary_path.read_text())
summary_data['lower_solids_check']={'criterion':'Base > nearest external SHG +5m, SHG within10m. Supporting footprint union: lower base <= SHG+2m, lower top >= target base-0.5m. Area diagnostic only, not ray validation.','candidates':len(rows),'with_lower_overlapping_solid':sum(bool(x['lower_overlapping_records']) for x in rows),'over_90percent_supported_area':sum(x['ground_to_tower_supported_area_fraction']>.9 for x in rows)}
summary_path.write_text(json.dumps(summary_data,ensure_ascii=False,indent=2))
