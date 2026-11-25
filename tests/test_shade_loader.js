"use strict";
const {test}=require("node:test"),assert=require("node:assert/strict");
const ShadeLoader=require("../src/sunroute/web/shade-loader.js");
const stamp=h=>`2026-10-13T${h}:00:00+08:00`;
test("late shade response cannot replace a newer selection",async()=>{
  const pending=[],ready=[],starts=[];
  const loader=new ShadeLoader({fetchFrame:timestamp=>new Promise(resolve=>pending.push({timestamp,resolve})),
    onStart:()=>starts.push(true),onReady:s=>ready.push(s.timestamp),onError:e=>{throw e;}});
  const first=loader.load(stamp("10")),second=loader.load(stamp("14"));
  pending[1].resolve({timestamp:stamp("14")});await second;
  pending[0].resolve({timestamp:stamp("10")});await first;
  assert.deepEqual(ready,[stamp("14")]);assert.equal(starts.length,2);assert.equal(loader.cache.size,1);
});
test("cache is bounded, canonicalizes UTC and refreshes LRU order",async()=>{
  let calls=0;const loader=new ShadeLoader({limit:2,fetchFrame:async timestamp=>{calls++;return{timestamp};},
    onStart:()=>{},onReady:()=>{},onError:e=>{throw e;}});
  await loader.load(stamp("10"));await loader.load(stamp("12"));
  await loader.load("2026-10-13T02:00:00+00:00");assert.equal(calls,2);
  await loader.load(stamp("14"));assert.equal(loader.cache.size,2);
  assert.ok(loader.cache.has("2026-10-13T02:00:00.000Z"));
  assert.ok(!loader.cache.has("2026-10-13T04:00:00.000Z"));
});
test("wrong instant and rejected model never enter the cache",async()=>{
  const errors=[],ready=[];
  const loader=new ShadeLoader({fetchFrame:async()=>({timestamp:stamp("12")}),onStart:()=>{},
    onReady:s=>ready.push(s),onError:e=>errors.push(e)});
  await loader.load(stamp("10"));assert.equal(errors.length,1);assert.equal(ready.length,0);assert.equal(loader.cache.size,0);
  loader.validate=()=>{throw Error("wrong model");};await loader.load(stamp("12"));
  assert.equal(errors.length,2);assert.equal(loader.cache.size,0);
});
