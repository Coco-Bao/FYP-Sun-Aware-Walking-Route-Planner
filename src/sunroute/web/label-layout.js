"use strict";
// Screen-space label placement. Omitted labels remain available to search.
(() => {
  const intersects = (a, b) => a.x < b.x + b.w && a.x + a.w > b.x && a.y < b.y + b.h && a.y + a.h > b.y;
  const contains = (r, p) => p[0] >= r.x && p[0] <= r.x + r.w && p[1] >= r.y && p[1] <= r.y + r.h;
  const extent = points => {
    const xs = points.map(p => p[0]), ys = points.map(p => p[1]);
    const x = Math.min(...xs), y = Math.min(...ys);
    return { x, y, w: Math.max(...xs) - x, h: Math.max(...ys) - y };
  };
  function segmentHits(a, b, r) {
    // Liang閳ユ弮arsky: includes touching, including zero-length vertical projections.
    let lo = 0, hi = 1;
    const dx = b[0] - a[0], dy = b[1] - a[1];
    for (const [p, q] of [[-dx,a[0]-r.x],[dx,r.x+r.w-a[0]],[-dy,a[1]-r.y],[dy,r.y+r.h-a[1]]]) {
      if (p === 0) { if (q < 0) return false; continue; }
      const t = q / p;
      if (p < 0) lo = Math.max(lo, t); else hi = Math.min(hi, t);
      if (lo > hi) return false;
    }
    return true;
  }
  function inRing(p, ring) {
    let inside = false;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const a = ring[i], b = ring[j];
      if ((a[1] > p[1]) !== (b[1] > p[1]) && p[0] < (b[0]-a[0])*(p[1]-a[1])/(b[1]-a[1])+a[0]) inside = !inside;
    }
    return inside;
  }
  function polygonHits(rings, r) {
    for (const ring of rings) {
      for (let i = 0; i < ring.length; i++) {
        if (contains(r, ring[i]) || segmentHits(ring[i], ring[(i+1)%ring.length], r)) return true;
      }
    }
    return [[r.x,r.y],[r.x+r.w,r.y],[r.x,r.y+r.h],[r.x+r.w,r.y+r.h]].some(p => inRing(p,rings[0]) && !rings.slice(1).some(h => inRing(p,h)));
  }
  class Grid {
    constructor(width, height) { this.cells = new Map(); this.width = width; this.height = height; }
    keys(r) {
      if (r.x > this.width || r.y > this.height || r.x+r.w < 0 || r.y+r.h < 0) return [];
      const keys = [];
      for (let x = Math.floor(Math.max(0,r.x)/48); x <= Math.floor(Math.min(this.width,r.x+r.w)/48); x++) {
        for (let y = Math.floor(Math.max(0,r.y)/48); y <= Math.floor(Math.min(this.height,r.y+r.h)/48); y++) keys.push(`${x}:${y}`);
      }
      return keys;
    }
    add(item) { for (const key of this.keys(item.box)) { if (!this.cells.has(key)) this.cells.set(key, []); this.cells.get(key).push(item); } }
    nearby(box) { return [...new Set(this.keys(box).flatMap(k => this.cells.get(k) || []))]; }
  }
  // Midpoints of horizontal interior spans stay inside concavities and outside holes.
  function interior(rings) {
    const box = extent(rings[0]);
    let best = null, score = -1;
    for (const fraction of [.5,.4,.6,.3,.7,.2,.8,.1,.9]) {
      const y = box.y + box.h * fraction, xs = [];
      for (const ring of rings) for (let i=1; i<ring.length; i++) {
        const a=ring[i-1], b=ring[i];
        if ((a[1]>y)!==(b[1]>y)) xs.push(a[0]+(y-a[1])*(b[0]-a[0])/(b[1]-a[1]));
      }
      xs.sort((a,b)=>a-b);
      for (let i=1; i<xs.length; i+=2) {
        const value=(xs[i]-xs[i-1])*(1-Math.abs(.5-fraction));
        if(value>score){ score=value; best=[(xs[i]+xs[i-1])/2,y]; }
      }
    }
    return best;
  }
  function fits(rings,box) {
    if (!inRing([box.x,box.y],rings[0]) || rings.slice(1).some(r=>inRing([box.x,box.y],r))) return false;
    return !rings.some(r=>r.some((p,i)=>segmentHits(p,r[(i+1)%r.length],box)));
  }
  function buildingAngle(ring){
    // Weight edge directions by length; opposite edges share the same axis.
    let xx=0,xy=0;
    for(let i=1;i<ring.length;i++){
      const dx=ring[i][0]-ring[i-1][0],dy=ring[i][1]-ring[i-1][1];
      const length=Math.hypot(dx,dy);
      if(length){xx+=(dx*dx-dy*dy)/length;xy+=2*dx*dy/length;}
    }
    return Math.max(-Math.PI/5,Math.min(Math.PI/5,Math.atan2(xy,xx)/2));
  }
  function* placements(p){
    const [x,y]=p.screen,w=p.width,h=p.height;
    const plain={width:w,height:h};
    const at=(cx,cy,form,angle=0)=>{
      const c=Math.abs(Math.cos(angle)),s=Math.abs(Math.sin(angle));
      const bw=c*form.width+s*form.height,bh=s*form.width+c*form.height;
      return {...form,angle,box:{x:cx-bw/2,y:cy-bh/2,w:bw,h:bh}};
    };
    if(!p.rings){
      if(p.poi){
        const offset=(p.poiRadius||12)+4;
        for(const [cx,cy] of [[x+w/2+offset,y],[x-w/2-offset,y],[x,y-h/2-offset],[x,y+h/2+offset]])yield at(cx,cy,plain);
        return;
      }
      yield at(x,y,plain);
      if(!p.path)for(const [cx,cy] of [[x,y-h/2-3],[x,y+h/2+3],[x+w/2+3,y-h/2-3],[x-w/2-3,y+h/2+3]])yield at(cx,cy,plain);
      return;
    }
    const forms=p.wrap?[plain,p.wrap]:[plain];
    const angle=buildingAngle(p.rings[0]);
    for(const tilt of Math.abs(angle)>.10?[0,angle]:[0]){
      const c=Math.cos(tilt),s=Math.sin(tilt);
      // In the text's local axes the exact rotated text rectangle is axis-aligned.
      const rings=p.rings.map(r=>r.map(([px,py])=>[(px-x)*c+(py-y)*s,(py-y)*c-(px-x)*s]));
      const alternate=interior(rings);
      for(const form of forms)for(const [dx,dy] of alternate?[[0,0],alternate]:[[0,0]]){
        if(fits(rings,{x:dx-form.width/2,y:dy-form.height/2,w:form.width,h:form.height}))
          yield at(x+dx*c-dy*s,y+dx*s+dy*c,form,tilt);
      }
    }
    if(p.allowOutside){
      const bounds=extent(p.rings[0]);
      for(const [cx,cy] of [[x,bounds.y-h/2-4],[x,bounds.y+bounds.h+h/2+4],
                            [bounds.x-w/2-4,y],[bounds.x+bounds.w+w/2+4,y]])yield at(cx,cy,plain);
    }
  }
  function layout({width,height,places,roads=[],buildings=[],reserved=[],maxLabels=40}) {
    const grid=new Grid(width,height), placed=[], omitted=[];
    for(const box of reserved) grid.add({box,markerPlaceId:box.markerPlaceId});
    for(const road of roads){
      const box=extent(road);
      grid.add({road,box:{x:box.x-3,y:box.y-3,w:box.w+6,h:box.h+6}});
    }
    for(const rings of buildings) grid.add({box:extent(rings[0]),rings});
    const sorted=[...places].sort((a,b)=>Number(!!b.selected)-Number(!!a.selected)||b.importance-a.importance||a.place_id.localeCompare(b.place_id));
    const names=new Map(),shownStreets=new Set();
    for(const p of sorted){
      const [x,y]=p.screen;
      if(placed.length>=maxLabels)break;
      if(x<0 || y<0 || x>width || y>height || (p.path && shownStreets.has(p.place_id)))continue;
      if((names.get(p.display_name)||[]).some(q=>Math.hypot(x-q[0],y-q[1])<110))continue;
      let found;
      for(const candidate of placements(p)){
        const box=candidate.box,w=box.w,h=box.h;
        if(box.x<2 || box.y<2 || box.x+w>width-2 || box.y+h>height-2)continue;
        if(grid.nearby(box).some(o=>{
          if(!intersects(box,o.box)) return false;
          if(o.road) return segmentHits(...o.road,{x:box.x-3,y:box.y-3,w:w+6,h:h+6});
          if(o.rings) return !p.allowBuildingOverlap && o.rings!==p.rings && !p.path && polygonHits(o.rings,box);
          return true;
        })) continue;
        found=candidate; break;
      }
      if(!found){omitted.push(p);continue;}
      placed.push({...p,...found});
      if(p.path)shownStreets.add(p.place_id);
      if(p.display_name){if(!names.has(p.display_name)) names.set(p.display_name,[]); names.get(p.display_name).push([x,y]);}
      const r=found.box;
      grid.add({box:{x:r.x-4,y:r.y-2,w:r.w+8,h:r.h+4}});
    }
    return {placed,omitted};
  }
  function poiDisplay(place,metresPerPixel,selected=false){
    const station=place.kind==="station",bridge=place.kind==="footbridge";
    const limit=station?18:place.terminal_type==="FTE"?6:place.terminal_type==="BTE"?3:
      place.terminal_type==="TST"?2:1.2;
    const size=Math.round(Math.max(station?18:16,(station?40:30)/Math.sqrt(Math.max(1,metresPerPixel))));
    return {visible:!bridge&&(selected||metresPerPixel<=limit),
      size:selected?Math.max(station?28:24,size):size,
      label:selected||metresPerPixel<=(station?4:(bridge?0.8:1.5)),
      spacing:metresPerPixel>6?90:metresPerPixel>2?56:34};
  }
  const api={layout,extent,interior,intersects,segmentHits,polygonHits,poiDisplay};
  if (typeof module !== "undefined") module.exports = api;
  globalThis.SunrouteLabels = api;
})();
