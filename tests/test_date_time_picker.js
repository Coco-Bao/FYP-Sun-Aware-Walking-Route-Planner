"use strict";
const {test}=require("node:test"),assert=require("node:assert/strict");
const Picker=require("../src/sunroute/web/date-time-picker.js");

// Exercise the real commit/sync code with the clock field still focused, exactly
// as it is during pointer selection. No browser timing or mocked commit logic.
function fixture(value="2026-10-13T10:00"){
  const fields=new Map(),changes=[];
  const el=id=>{
    if(!fields.has(id))fields.set(id,{value:"",textContent:"",disabled:false,hidden:true,
      classList:{toggle(){}},setAttribute(){}});
    return fields.get(id);
  };
  const picker=Object.create(Picker.prototype);
  Object.assign(picker,{$:el,language:()=>"en",t:key=>key,input:el("time"),
    dateBtn:el("time-toggle"),dateStepper:el("date-stepper"),prevDayBtn:el("date-prev-day"),
    nextDayBtn:el("date-next-day"),datePanel:el("date-popover"),clockInput:el("time-clock-input"),
    clockBtn:el("time-clock-toggle"),clockPill:el("clock-pill"),clockPanel:el("clock-popover")});
  picker.input.value=value;picker.clockInput.value=value.slice(11,16);
  picker.input.dispatchEvent=event=>changes.push({type:event.type,value:picker.input.value,visible:picker.clockInput.value});
  global.document={activeElement:picker.clockInput};
  return {picker,changes};
}

test("dropdown selection cannot be overwritten by the following blur commit",()=>{
  const {picker:p,changes}=fixture();
  p.commit(p.currentDate(),"14:00");
  assert.equal(p.clockInput.value,"14:00");
  p.commitTypedClock(); // Same method called when leaving the text input.
  assert.equal(p.input.value,"2026-10-13T14:00");
  assert.deepEqual(changes,[{type:"change",value:"2026-10-13T14:00",visible:"14:00"}]);
});

test("repeated arrow steps accumulate while input remains focused",()=>{
  const {picker:p,changes}=fixture();
  p.stepClock(15);p.stepClock(15);p.stepClock(15);p.commitTypedClock();
  assert.equal(p.input.value,"2026-10-13T10:45");
  assert.equal(p.clockInput.value,"10:45");assert.equal(changes.length,3);
  assert.ok(changes.every(x=>x.visible===x.value.slice(11,16)));
});

test("ordinary sync preserves a typed draft; committing publishes it once",()=>{
  const {picker:p,changes}=fixture();
  p.clockInput.value="09:37";p.sync();
  assert.equal(p.clockInput.value,"09:37");assert.equal(p.input.value,"2026-10-13T10:00");
  p.commitTypedClock();p.commitTypedClock();
  assert.equal(p.input.value,"2026-10-13T09:37");assert.equal(changes.length,1);
});

test("typed clock formats normalize even before losing focus",()=>{
  const {picker:p}=fixture();
  for(const [raw,expected]of [["9","09:00"],["0930","09:30"],["9：30","09:30"],["9.30","09:30"],["23:59","23:59"]]){
    p.clockInput.value=raw;p.commitTypedClock();
    assert.equal(p.clockInput.value,expected);assert.equal(p.currentClock(),expected);
  }
});

test("invalid clock or calendar date never reaches the query value",()=>{
  const {picker:p,changes}=fixture();
  for(const [date,time]of [["2026-02-29","10:00"],["2026-02-30","10:00"],["0000-01-01","10:00"],
    ["2026-10-13","24:00"],["2026-10-13","10:60"],["2026-10-13",null],["2026-10-13",45]]){
    assert.equal(p.commit(date,time),false);
    assert.equal(p.input.value,"2026-10-13T10:00");
  }
  p.clockInput.value="25:30";assert.equal(p.commitTypedClock(),false);
  assert.equal(p.clockInput.value,"10:00");assert.equal(changes.length,0);
  assert.equal(p.commit("2028-02-29","10:00"),true);
});

test("day arrows preserve typed minutes across leap day and month boundary",()=>{
  const {picker:p}=fixture("2028-02-28T10:00");p.clockInput.value="22:37";
  p.stepDay(1);assert.equal(p.input.value,"2028-02-29T22:37");
  p.stepDay(1);assert.equal(p.input.value,"2028-03-01T22:37");
  p.stepDay(-1);assert.equal(p.input.value,"2028-02-29T22:37");
});

test("clock steps wrap within the selected day without producing 24:00",()=>{
  const {picker:p}=fixture("2026-10-13T23:45");p.stepClock(15);
  assert.equal(p.input.value,"2026-10-13T00:00");
  p.stepClock(-1);assert.equal(p.input.value,"2026-10-13T23:59");
});
