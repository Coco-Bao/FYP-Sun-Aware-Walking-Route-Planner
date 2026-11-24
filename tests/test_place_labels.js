"use strict";
const test=require("node:test"),assert=require("node:assert/strict");
const {layout,intersects,segmentHits,polygonHits}=require("../src/sunroute/web/label-layout.js");
const {poiDisplay}=require("../src/sunroute/web/label-layout.js");
const place=(id,x=200,y=150)=>({place_id:id,screen:[x,y],width:80,height:24,importance:100});
test("nearby labels never overlap",()=>{
  const result=layout({width:500,height:400,places:Array.from({length:20},(_,i)=>place(String(i)))});
  for(let i=0;i<result.placed.length;i++)for(let j=0;j<i;j++)assert.equal(intersects(result.placed[i].box,result.placed[j].box),false);
});
test("roads and building footprints are protected",()=>{
  const roads=[[[0,150],[500,150]],[[200,0],[200,400]]];
  const building=[[[210,170],[400,170],[400,300],[210,300],[210,170]]];
  const result=layout({width:500,height:400,places:[place("a"),place("b",300,210)],roads,buildings:[building]});
  assert.ok(result.placed.length);
  for(const p of result.placed){assert.equal(polygonHits(building,p.box),false);for(const r of roads)assert.equal(segmentHits(r[0],r[1],p.box),false);}
});
test("impossible labels omitted instead of forced on buildings",()=>{
  const building=[[[0,0],[500,0],[500,400],[0,400],[0,0]]];
  const result=layout({width:500,height:400,places:[place("a")],buildings:[building]});
  assert.equal(result.placed.length,0);assert.equal(result.omitted.length,1);
});
test("selected and major places receive limited label budget",()=>{
  const minor={...place("minor",100,100),importance:10},major={...place("major",300,200),importance:100};
  assert.equal(layout({width:500,height:400,places:[minor,major],maxLabels:1}).placed[0].place_id,"major");
  minor.selected=true;assert.equal(layout({width:500,height:400,places:[minor,major],maxLabels:1}).placed[0].place_id,"minor");
});
test("building courtyard interior can hold a label",()=>{
  const rings=[[[0,0],[500,0],[500,400],[0,400],[0,0]],[[100,100],[400,100],[400,300],[100,300],[100,100]]];
  assert.equal(polygonHits(rings,{x:200,y:150,w:80,h:24}),false);
});
test("small building labels can move outside their footprint without covering controls",()=>{
  const rings=[[[190,140],[210,140],[210,160],[190,160],[190,140]]];
  const result=layout({width:500,height:400,places:[{...place("small"),rings,allowOutside:true}],buildings:[rings],reserved:[{x:0,y:0,w:100,h:400}]});
  assert.equal(result.placed.length,1);
  assert.ok(result.placed[0].box.y+result.placed[0].box.h<140||result.placed[0].box.y>160);
});
test("POIs shrink and lose secondary detail at wider map scales",()=>{
  const station={kind:"station"},ferry={kind:"transport",terminal_type:"FTE"},bus={kind:"transport",terminal_type:"BTE"},tram={kind:"transport",terminal_type:"TST"};
  assert.equal(poiDisplay(station,.5).size,40);
  assert.equal(poiDisplay(station,.1).size,40);
  assert.ok(poiDisplay(station,4).size<poiDisplay(station,1).size);
  assert.equal(poiDisplay(station,8).label,false);
  assert.equal(poiDisplay(station,30).visible,false);
  assert.equal(poiDisplay(ferry,4).visible,true);
  assert.equal(poiDisplay(bus,4).visible,false);
  assert.equal(poiDisplay(tram,2.5).visible,false);
  assert.equal(poiDisplay({kind:"footbridge"},.1).visible,false);
});
test("selected endpoints stay recognisable even in a regional overview",()=>{
  const policy=poiDisplay({kind:"transport",terminal_type:"BTE"},50,true);
  assert.equal(policy.visible,true);assert.equal(policy.label,true);assert.ok(policy.size>=24);
});
