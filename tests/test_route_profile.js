"use strict";
const {test}=require("node:test"),assert=require("node:assert/strict");
const {runs}=require("../src/sunroute/web/route-profile.js");
test("merging consecutive categories preserves all length and does not mutate input",()=>{
  const profile={pieces:[
    {kind:"shaded",length_m:3,from_m:0,to_m:3,geometry_2d:[[0,0],[2,0]]},
    {kind:"shaded",length_m:2,from_m:3,to_m:5,geometry_2d:[[2,0],[3,0]]},
    {kind:"sunlit",length_m:4,from_m:5,to_m:9,geometry_2d:[[3,0],[3,4]]},
    {kind:"shaded",length_m:3,from_m:9,to_m:12,geometry_2d:[[3,4],[0,0]]}]};
  const before=JSON.stringify(profile),r=runs(profile);
  assert.equal(r.length,3);assert.equal(r[0].length_m,5);assert.equal(r[0].to_m,5);
  assert.deepEqual(r[0].geometry_2d,[[0,0],[2,0],[3,0]]);
  assert.equal(r.reduce((s,x)=>s+x.length_m,0),12);assert.equal(JSON.stringify(profile),before);
});
test("reversed intervals keep the supplied walking order",()=>{
  const r=runs({pieces:[{kind:"sheltered",length_m:2,from_m:0,to_m:2,geometry_2d:[[3,4],[3,2]]},
    {kind:"shaded",length_m:5,from_m:2,to_m:7,geometry_2d:[[3,2],[0,0]]}]});
  assert.deepEqual(r.map(x=>x.kind),["sheltered","shaded"]);
  assert.deepEqual(r[0].geometry_2d[0],[3,4]);
});
test("endpoint rounding is tolerated but real geometric gaps are rejected",()=>{
  const pieces=[{kind:"shaded",length_m:1,from_m:0,to_m:1,geometry_2d:[[0,0],[1,0]]},
    {kind:"shaded",length_m:1,from_m:1,to_m:2,geometry_2d:[[1+1e-8,0],[2,0]]}];
  assert.equal(runs({pieces}).length,1);
  pieces[1].geometry_2d[0]=[2,0];assert.throws(()=>runs({pieces}),/Discontinuous/);
});
