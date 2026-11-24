"use strict";
const {test}=require("node:test"),assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path");
const ui=require("../src/sunroute/web/i18n.js");
test("all messages have three translations and matching parameters",()=>{
  for(const[key,values]of Object.entries(ui.strings)){
    assert.equal(values.length,3,key);
    const parameters=value=>[...value.matchAll(/\{(\w+)\}/g)].map(m=>m[1]).sort();
    for(const value of values){assert.ok(value.trim(),key);assert.deepEqual(parameters(value),parameters(values[0]),key);}
  }
});
test("static and literal message keys exist",()=>{
  const html=fs.readFileSync(path.join(__dirname,"../src/sunroute/web/index.html"),"utf8");
  for(const match of html.matchAll(/data-i18n="([^"]+)"/g))assert.ok(ui.strings[match[1]],match[1]);
  const script=fs.readFileSync(path.join(__dirname,"../src/sunroute/web/app.js"),"utf8");
  for(const match of script.matchAll(/(?:\bt|\bstatus)\("([^"]+)"/g))assert.ok(ui.strings[match[1]],match[1]);
});
test("saved preference, Chinese variants and fallback are supported",()=>{
  assert.equal(ui.chooseLanguage("zh-Hant","en-US"),"zh-Hant");
  for(const hint of["zh-HK","zh-TW","zh-Hant"])assert.equal(ui.chooseLanguage(null,hint),"zh-Hant");
  assert.equal(ui.chooseLanguage("invalid","zh-CN"),"zh-Hans");
  assert.equal(ui.chooseLanguage(null,"en-GB"),"en");
});
test("place display changes without modifying metadata or identity",()=>{
  const place={place_id:"site:1",name:"利基商業大廈",name_en:"Lee Kee Commercial Building"},original={...place};
  assert.equal(ui.placeName(place,"en"),"Lee Kee Commercial Building");
  assert.equal(ui.placeName(place,"zh-Hant"),"利基商業大廈");
  assert.equal(ui.placeName(place,"zh-Hans"),"利基商业大厦");
  assert.deepEqual(place,original);
  assert.equal(ui.toSimplified("德輔道中／中環街市／港鐵車站"),"德辅道中／中环街市／港铁车站");
  assert.equal(ui.placeName({name:"示例地点 A",name_en:"Demo place A"},"zh-Hant"),"示例地點 A");
});
test("parameters remain plain strings and missing keys fail visibly",()=>{
  assert.equal(ui.translate("en","complete",{from:"<script>",to:"IFC"}),"Comparison complete · <script> → IFC");
  assert.throws(()=>ui.translate("en","unknown-key"),/Missing translation/);
});
test("missing building names never interrupt label rendering in any language",()=>{
  for(const language of ui.languages){
    for(const name of [undefined,null,""]){
      assert.equal(ui.placeName({name,name_en:"Central Building"},language),"Central Building");
      assert.equal(ui.placeName({name,name_en:null},language),"");
    }
  }
});
