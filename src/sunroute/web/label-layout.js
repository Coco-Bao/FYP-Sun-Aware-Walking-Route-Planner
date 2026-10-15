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
    // Liang–Barsky: includes touching, including zero-length vertical projections.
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
  function layout({ width, height, places, roads = [], buildings = [], reserved = [], maxLabels = 24, maxOffset = 115 }) {
    const grid = new Grid(width,height), placed = [], omitted = [];
    for (const road of roads) {
      const box = extent(road); box.x -= 4; box.y -= 4; box.w += 8; box.h += 8;
      grid.add({ box, road });
    }
    for (const rings of buildings) if (rings[0]?.length) grid.add({ box:extent(rings[0]), rings });
    for (const box of reserved) grid.add({ box, reserved:true });
    const sorted = [...places].sort((a,b) => Number(!!b.selected)-Number(!!a.selected) || b.importance-a.importance || a.place_id.localeCompare(b.place_id));
    for (const p of sorted) {
      const [x,y] = p.screen;
      if (x < 0 || y < 0 || x > width || y > height) continue;
      if (placed.length >= maxLabels) { omitted.push(p); continue; }
      let found = null;
      const gaps = [12,25,45,75,115,160,maxOffset].filter((gap,index,all)=>gap<=maxOffset&&all.indexOf(gap)===index);
      for (const gap of gaps) {
        const w = p.width, h = p.height;
        const candidates = [[x+gap,y-h/2],[x-w-gap,y-h/2],[x-w/2,y-h-gap],[x-w/2,y+gap],
          [x+gap,y-h-gap],[x-w-gap,y-h-gap],[x+gap,y+gap],[x-w-gap,y+gap]];
        for (const [left,top] of candidates) {
          const box = {x:left,y:top,w,h};
          if (left < 6 || top < 6 || left+w > width-6 || top+h > height-6) continue;
          const blocked = grid.nearby(box).some(o => {
            if (!intersects(box,o.box)) return false;
            if (o.road) return segmentHits(o.road[0],o.road[1],{x:box.x-4,y:box.y-4,w:w+8,h:h+8});
            return o.rings ? polygonHits(o.rings,box) : true;
          });
          if (!blocked) { found = box; break; }
        }
        if (found) break;
      }
      if (found) {
        placed.push({...p,box:found});
        grid.add({box:{x:found.x-5,y:found.y-4,w:found.w+10,h:found.h+8},reserved:true});
      } else omitted.push(p);
    }
    return { placed, omitted };
  }
  const api = { layout, intersects, segmentHits, polygonHits };
  if (typeof module !== "undefined") module.exports = api;
  globalThis.SunrouteLabels = api;
})();
