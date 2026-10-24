"use strict";
const $ = id => document.getElementById(id), ns = "http://www.w3.org/2000/svg", svg = $("map");
const selections={origin:null,destination:null};
const searches={origin:{serial:0,index:-1,hits:[]},destination:{serial:0,index:-1,hits:[]}};
const i18n=SunrouteI18n;
let savedLanguage;try{savedLanguage=localStorage.getItem("sunroute.language");}catch{}
let language=i18n.chooseLanguage(savedLanguage,navigator.language);
const t=(key,params)=>i18n.translate(language,key,params),placeName=place=>i18n.placeName(place,language);
let data,view,fullView,initialTime,target="origin",generation=0,controller,drag,frame,resolved,shadeReady=false;
let lastLayout={placed:[],omitted:[]};
let lastResult=null,lastStatus={key:"loading",params:{},error:false},nearbyPlaces=[],shadeData;
const entryDetails={origin:[],destination:[]};
const metres=value=>value==null?t("unavailable"):`${value.toFixed(2)} m`;
function renderStatus(){
  const params=Object.fromEntries(Object.entries(lastStatus.params).map(([k,v])=>[k,v?.place_id?placeName(v):v]));
  $("status").textContent=t(lastStatus.key,params);$("status").dataset.error=String(lastStatus.error);
}
function status(key,params={},error=false){lastStatus={key,params,error};renderStatus();}
function entryLabel(entry,place){
  const detail=(entry.access_details||[]).map(row=>["street","floor"].map(key=>language==="en"?(row[key+"_en"]||row[key]):language==="zh-Hans"?i18n.toSimplified(row[key]):row[key]).filter(Boolean).join(" · ")).filter(Boolean).join(" / ")||t("accessChannel");
  return `${placeName(place)} · ${detail} · ${t("height",{height:entry.point_3d[2].toFixed(2)})}`;
}
function renderEntries(role){
  const select=$(role+"-entry"),value=select.value;
  select.replaceChildren(new Option(t("autoAccess"),""));
  if(selections[role])for(const entry of entryDetails[role])select.append(new Option(entryLabel(entry,selections[role]),entry.entry_id));
  select.value=[...select.options].some(o=>o.value===value)?value:"";
}
function renderSuggestions(role){
  const state=searches[role],list=$(role+"-suggestions");list.replaceChildren();
  for(const[index,place]of state.hits.entries()){
    const button=document.createElement("button");button.type="button";button.id=`${role}-hit-${index}`;button.setAttribute("role","option");button.setAttribute("aria-selected",String(index===state.index));
    const name=document.createElement("strong"),detail=document.createElement("span");name.textContent=placeName(place);detail.textContent=`${t(place.kind||"place")} · ${language==="en"?place.name:place.name_en||placeName(place)}`;
    button.append(name,detail);button.onclick=()=>selectPlace(role,place);list.append(button);
  }
  if(!state.hits.length){const p=document.createElement("p");p.textContent=t("noPlaces");list.append(p);}
}
function renderNearby(){
  $("candidate-list").replaceChildren();
  for(const place of nearbyPlaces){const button=document.createElement("button");button.type="button";button.textContent=placeName(place);button.onclick=()=>{selectPlace(target,place);picking(target==="origin"?"destination":"origin");};$("candidate-list").append(button);}
}
function applyLanguage(){
  document.documentElement.lang=language;document.title=t("title");$("language").value=language;
  document.querySelectorAll("[data-i18n]").forEach(el=>el.textContent=t(el.dataset.i18n));
  for(const[role,key]of[["origin","originPlaceholder"],["destination","destinationPlaceholder"]]){
    $(role).placeholder=t(key);$(role+"-entry").setAttribute("aria-label",t(role+"Access"));
    if(selections[role])$(role).value=placeName(selections[role]);renderEntries(role);renderSuggestions(role);
  }
  for(const[id,key]of[["zoom-in","zoomIn"],["zoom-out","zoomOut"],["map","mapAria"]])$(id).setAttribute("aria-label",t(key));
  picking(target);chips();renderNearby();renderResult();renderStatus();
  if(data){
    const mock=data.exposure?.coverage.statuses.mock>0;$("badge").textContent=t(data.artificial_geometry?"artificial":mock?"mockBadge":data.exposure?"computedBadge":"noExposure");
    $("building-info").textContent=t("buildingInfo",{count:data.buildings.length});
    $("versions").textContent=t("versions",{network:data.network_version,exposure:data.exposure?.exposure_version||t("notLoaded")});
  }else $("badge").textContent=t(location.protocol==="file:"?"fileBadge":lastStatus.key==="loadError"?"loadFailed":"loading");
  if(shadeData)$("shade-info").textContent=t("shadeInfo",{spacing:shadeData.sample_spacing_max_3d_m});scheduleMap();
}
$("language").addEventListener("change",()=>{language=$("language").value;try{localStorage.setItem("sunroute.language",language);}catch{}applyLanguage();});
function element(tag,attrs){const el=document.createElementNS(ns,tag);for(const [k,v]of Object.entries(attrs))el.setAttribute(k,v);return el;}
function bounds(points){
  let x=Infinity,y=Infinity,X=-Infinity,Y=-Infinity;
  for(const p of points){x=Math.min(x,p[0]);X=Math.max(X,p[0]);y=Math.min(y,-p[1]);Y=Math.max(Y,-p[1]);}
  const pad=Math.max(X-x,Y-y,1)*.14;return[x-pad,y-pad,Math.max(X-x,1)+2*pad,Math.max(Y-y,1)+2*pad];
}
function scheduleMap(){if(frame)cancelAnimationFrame(frame);frame=requestAnimationFrame(()=>{frame=null;renderLabels();markers();});}
function setView(v){view=v;svg.setAttribute("viewBox",v.join(" "));scheduleMap();}
function picking(role){target=role;$("pick-state").textContent=t(role==="origin"?"pickOrigin":"pickDestination");}
function chips(){
  $("selected-places").replaceChildren();
  for(const role of ["origin","destination"]){
    const place=selections[role];if(!place)continue;
    const button=document.createElement("button");button.type="button";button.textContent=`${t(role)} · ${placeName(place)}`;
    button.onclick=()=>setView(bounds([place.point_3d.map((v,i)=>i<2?v-90:v),place.point_3d.map((v,i)=>i<2?v+90:v)]));
    $("selected-places").append(button);
  }
}
function markers(){
  $("markers").replaceChildren();if(!view||!data)return;
  const scale=Math.max(view[2]/Math.max(svg.clientWidth,1),view[3]/Math.max(svg.clientHeight,1));
  for(const[role,color]of[["origin","#205944"],["destination","#b46034"]]){
    const p=resolved?.[role]?.entry.point_3d||selections[role]?.point_3d;
    if(p)$("markers").append(element("circle",{cx:p[0],cy:-p[1],r:scale*7,fill:color,class:"marker"}));
  }
}
function invalidate(){
  generation++;controller?.abort();resolved=null;lastResult=null;$("routes").replaceChildren();$("results").hidden=true;$("candidates").hidden=true;
  $("submit").disabled=!data;chips();scheduleMap();status("ready");
}
function hideSuggestions(role){
  $(role+"-suggestions").hidden=true;$(role).setAttribute("aria-expanded","false");$(role).removeAttribute("aria-activedescendant");searches[role].index=-1;searches[role].serial++;
}
async function selectPlace(role,place){
  place=data.places.find(p=>p.place_id===place.place_id)||place;
  selections[role]=place;$(role).value=placeName(place);hideSuggestions(role);searches[role].serial++;invalidate();
  const revision=searches[role].entryRevision=(searches[role].entryRevision||0)+1;
  entryDetails[role]=[];$(role+"-entry").value="";renderEntries(role);$(role+"-access").hidden=false;
  try{
    const response=await fetch("/api/place?place_id="+encodeURIComponent(place.place_id));if(!response.ok)throw Error("place");
    const detail=await response.json();if(selections[role]?.place_id!==place.place_id||searches[role].entryRevision!==revision)return;
    entryDetails[role]=detail.entries;renderEntries(role);
  }catch{if(selections[role]?.place_id===place.place_id)status("entryError",{},true);}
}
async function suggestions(role){
  const state=searches[role],serial=++state.serial,query=$(role).value.trim();
  try{
    const response=await fetch("/api/places?q="+encodeURIComponent(query));if(!response.ok)throw Error("search");
    const result=await response.json();if(serial!==state.serial)return;
    state.hits=result.places;state.index=-1;const list=$(role+"-suggestions");renderSuggestions(role);
    list.hidden=false;$(role).setAttribute("aria-expanded","true");
  }catch{if(serial===state.serial)status("searchError",{},true);}
}
async function ensureSelection(role){
  if(selections[role]&&$(role).value===placeName(selections[role]))return true;
  const query=$(role).value.trim(),response=await fetch("/api/places?q="+encodeURIComponent(query));if(!response.ok)throw Error("search");
  const result=await response.json();if($(role).value.trim()!==query)return false;
  const exact=result.places.filter(p=>p.exact_match);
  if(exact.length===1){await selectPlace(role,exact[0]);return true;}
  await suggestions(role);status(exact.length>1?"ambiguous":"chooseSuggestion",{},true);return false;
}
for(const role of["origin","destination"]){
  let timer;
  $(role).addEventListener("input",()=>{selections[role]=null;searches[role].serial++;$(role+"-access").hidden=true;invalidate();clearTimeout(timer);timer=setTimeout(()=>suggestions(role),140);});
  $(role).addEventListener("focus",()=>{if(!selections[role])suggestions(role);});
  $(role).addEventListener("keydown",event=>{
    const state=searches[role],list=$(role+"-suggestions");
    if(event.key==="Escape"){hideSuggestions(role);return;}
    if(["ArrowDown","ArrowUp"].includes(event.key)&&!list.hidden&&state.hits.length){
      event.preventDefault();state.index=(state.index+(event.key==="ArrowDown"?1:-1)+state.hits.length)%state.hits.length;
      [...list.children].forEach((el,i)=>el.setAttribute("aria-selected",String(i===state.index)));$(role).setAttribute("aria-activedescendant",`${role}-hit-${state.index}`);list.children[state.index].scrollIntoView({block:"nearest"});
    }else if(event.key==="Enter"&&!list.hidden&&state.index>=0){event.preventDefault();selectPlace(role,state.hits[state.index]);}
  });
  $(role+"-entry").onchange=invalidate;
}
document.addEventListener("click",event=>{for(const role of["origin","destination"])if(event.target!==$(role)&&!$(role+"-suggestions").contains(event.target))hideSuggestions(role);});

// Omit labels with no free slot instead of painting over roads or buildings.
function renderLabels(){
  if(!data||!view)return;const matrix=svg.getScreenCTM();if(!matrix)return;
  const rect=svg.getBoundingClientRect(),width=rect.width,height=rect.height;
  const project=p=>{const q=new DOMPoint(p[0],-p[1]).matrixTransform(matrix);return[q.x-rect.left,q.y-rect.top];};
  const mpp=Math.max(view[2]/width,view[3]/height),threshold=mpp>2?95:mpp>.8?75:mpp>.25?50:0;
  const ctx=document.createElement("canvas").getContext("2d");ctx.font="600 12px system-ui";
  const selected=new Set(Object.values(selections).filter(Boolean).map(p=>p.place_id));
  const visible=data.places.filter(p=>p.importance>=threshold||selected.has(p.place_id)).map(p=>({...p,display_name:placeName(p),screen:project(p.point_3d),width:Math.min(184,Math.ceil(ctx.measureText(placeName(p)).width)+12),height:24,selected:selected.has(p.place_id)}));
  const roads=[];
  for(const segment of data.segments)for(let i=1;i<segment.geometry_3d.length;i++)roads.push([project(segment.geometry_3d[i-1]),project(segment.geometry_3d[i])]);
  for(const line of $("routes").children){
    const points=[...line.points].map(p=>{const q=new DOMPoint(p.x,p.y).matrixTransform(matrix);return[q.x-rect.left,q.y-rect.top];});
    for(let i=1;i<points.length;i++)roads.push([points[i-1],points[i]]);
  }
  const buildings=[];if($("show-buildings").checked)for(const b of data.buildings)for(const polygon of b.geometry_2d)buildings.push(polygon.map(ring=>ring.map(project)));
  const legend=document.querySelector(".map-key").getBoundingClientRect();
  const reserved=[{x:legend.left-rect.left-5,y:legend.top-rect.top-5,w:legend.width+10,h:legend.height+10}];
  for(const role of["origin","destination"]){const point=resolved?.[role]?.entry.point_3d||selections[role]?.point_3d;if(point){const[x,y]=project(point);reserved.push({x:x-9,y:y-9,w:18,h:18});}}
  lastLayout=SunrouteLabels.layout({width,height,places:visible,roads,buildings,reserved,maxLabels:mpp>2?10:mpp>.8?20:36,maxOffset:mpp>2?210:115});
  $("place-labels").replaceChildren();$("label-leaders").replaceChildren();
  for(const p of lastLayout.placed){
    const button=document.createElement("button");button.type="button";button.className="place-label "+p.kind;button.textContent=p.display_name;button.title=placeName(p);button.dataset.placeId=p.place_id;
    for(const[k,v]of Object.entries({left:p.box.x,top:p.box.y,width:p.box.w,height:p.box.h}))button.style[k]=v+"px";
    button.onclick=()=>{selectPlace(target,p);picking(target==="origin"?"destination":"origin");};$("place-labels").append(button);
    const q=new DOMPoint(rect.left+p.box.x+p.box.w/2,rect.top+p.box.y+p.box.h/2).matrixTransform(matrix.inverse());
    $("label-leaders").append(element("line",{x1:p.point_3d[0],y1:-p.point_3d[1],x2:q.x,y2:q.y,class:"label-leader"}));
  }
  $("label-note").textContent=t("labelNote",{shown:lastLayout.placed.length,total:data.places.length});
}
function selectNear(clientX,clientY){
  if(!data)return;const matrix=svg.getScreenCTM(),hits=[];
  for(const place of data.places){const p=new DOMPoint(place.point_3d[0],-place.point_3d[1]).matrixTransform(matrix),d=Math.hypot(p.x-clientX,p.y-clientY);if(d<16)hits.push([d,place]);}
  hits.sort((a,b)=>a[0]-b[0]||b[1].importance-a[1].importance);
  if(!hits.length){status("mapPickHint");return;}
  if(hits.length===1){selectPlace(target,hits[0][1]);picking(target==="origin"?"destination":"origin");return;}
  nearbyPlaces=hits.map(hit=>hit[1]);renderNearby();
  $("candidates").hidden=false;
}
function draw(route,className){if(route?.status==="ok")$("routes").append(element("polyline",{points:route.geometry_3d.map(p=>`${p[0]},${-p[1]}`).join(" "),class:`route-line ${className}`}));}
function sunShare(route){return route?.sunlit_distance_m==null||!route.distance_m?t("shareUnavailable"):`${(100*route.sunlit_distance_m/route.distance_m).toFixed(1)}%`;}
function syncBuildings(){
  const shown=Boolean(data?.buildings?.length)&&$("show-buildings").checked;
  $("buildings").style.display=shown?"":"none";$("building-key").hidden=!shown;scheduleMap();
}
function syncShade(){
  const available=shadeReady&&$("time").value===initialTime;
  $("shade-control").hidden=!available;$("shade-key").hidden=!available||!$("show-shade").checked;
  $("shade-layer").style.display=available&&$("show-shade").checked?"":"none";
}
function drawShade(shade){
  const paths={sunlit:[],shaded:[],uncertain:[]};
  for(const piece of shade.pieces){
    if(!Object.hasOwn(paths,piece.status)||!piece.geometry_2d?.length)continue;
    paths[piece.status].push(piece.geometry_2d.map((p,i)=>`${i?"L":"M"}${p[0]},${-p[1]}`).join(" "));
  }
  $("shade-layer").replaceChildren();
  for(const [kind,parts] of Object.entries(paths))$("shade-layer").append(element("path",{d:parts.join(" "),class:`shade-line shade-${kind}`}));
  shadeData=shade;$("shade-info").textContent=t("shadeInfo",{spacing:shade.sample_spacing_max_3d_m});
  shadeReady=true;syncShade();
}
function renderResult(){
  if(!lastResult)return;
  const b=lastResult.baseline,c=lastResult.candidate,m=lastResult.metrics;
  $("baseline-distance").textContent=metres(b?.distance_m);$("candidate-distance").textContent=metres(c?.distance_m);$("baseline-sun").textContent=metres(b?.sunlit_distance_m);$("candidate-sun").textContent=metres(c?.sunlit_distance_m);
  $("baseline-share").textContent=sunShare(b);$("candidate-share").textContent=sunShare(c);
  $("reduction").textContent=m?.sunlit_reduction_m==null?t("unknownChange"):t("reduction",{distance:metres(m.sunlit_reduction_m)});$("detour").textContent=m?t("detour",{distance:metres(m.detour_distance_m)}):t("unfinished");
  const mock=m?.evidence==="mock"||b?.exposure_status==="mock"||c?.exposure_status==="mock";
  $("evidence").textContent=t(mock?"mockEvidence":m?.evidence==="computed"?"computedEvidence":"partialEvidence")+" "+t("entryEvidence");
}
function show(result){
  lastResult=result;const b=result.baseline,c=result.candidate;resolved=result.endpoints||null;
  $("routes").replaceChildren();draw(b,"baseline-line");draw(c,"candidate-line");$("results").hidden=false;renderResult();
  if(result.status==="ok")status("complete",{from:selections.origin,to:selections.destination});else queryError(result);
  const points=[...(b?.geometry_3d||[]),...(c?.geometry_3d||[])];for(const p of Object.values(selections).filter(Boolean))points.push(p.point_3d);
  if(points.length)setView(bounds(points));else scheduleMap();
}
function queryTime(){const value=$("time").value;if(data.exposure&&value===initialTime)return data.exposure.timestamp;return value+(value.length===16?":00":"")+"+08:00";}
function queryError(result){
  if(data?.exposure&&new Date(queryTime()).getTime()!==new Date(data.exposure.timestamp).getTime()){
    status("timeError",{time:initialTime.replace("T"," ")},true);return;
  }
  const coverage=data?.exposure?.coverage;
  if($("mode").value==="evaluation"&&coverage){
    if(coverage.statuses.mock){status("mockError",{},true);return;}
    const missing=coverage.omitted_segments+coverage.statuses.missing+coverage.statuses.failed;
    if(missing){status("coverageError",{total:coverage.network_segments,missing},true);return;}
  }
  status(i18n.strings[result.status]?result.status:"failed",{},true);
}
$("query").addEventListener("submit",async event=>{
  event.preventDefault();if(!data||!$("query").reportValidity())return;
  try{
    if(!await ensureSelection("origin")||!await ensureSelection("destination"))return;
    if(!selections.origin||!selections.destination||["origin","destination"].some(role=>$(role).value!==placeName(selections[role]))){status("changed",{},true);return;}
    invalidate();hideSuggestions("origin");hideSuggestions("destination");const version=generation;controller=new AbortController();$("submit").disabled=true;status("calculating");
    try{
      const body={network_version:data.network_version,origin_place:selections.origin.place_id,destination_place:selections.destination.place_id,timestamp:queryTime(),alpha:Number($("alpha").value),mode:$("mode").value,unknown_policy:"exclude"};
      for(const role of["origin","destination"])if($(role+"-entry").value)body[role+"_entry"]=$(role+"-entry").value;
      const response=await fetch("/api/compare",{method:"POST",headers:{"Content-Type":"application/json"},signal:controller.signal,body:JSON.stringify(body)});
      const result=await response.json();if(version!==generation)return;if(result.baseline)show(result);else queryError(result);
    }finally{if(version===generation)$("submit").disabled=false;}
  }catch(error){if(error.name!=="AbortError")status("connectionError",{},true);}
});
for(const id of["time","alpha","mode"])$(id).addEventListener("change",()=>{invalidate();if(id==="time")syncShade();});
$("show-shade").addEventListener("change",syncShade);
$("show-buildings").addEventListener("change",syncBuildings);
$("pick-origin").onclick=()=>picking("origin");$("pick-destination").onclick=()=>picking("destination");
$("swap").onclick=()=>{
  const a=selections.origin,b=selections.destination,at=$("origin").value,bt=$("destination").value;selections.origin=null;selections.destination=null;$("origin").value=bt;$("destination").value=at;
  for(const role of["origin","destination"])$(role+"-access").hidden=true;
  if(b)selectPlace("origin",b);if(a)selectPlace("destination",a);invalidate();
};
function zoom(factor){if(!view)return;const[x,y,w,h]=view;setView([x+w*(1-factor)/2,y+h*(1-factor)/2,w*factor,h*factor]);}
$("zoom-in").onclick=()=>zoom(.7);$("zoom-out").onclick=()=>zoom(1/.7);$("reset").onclick=()=>fullView&&setView([...fullView]);
document.querySelector(".map-shell").addEventListener("wheel",e=>{if(view){e.preventDefault();zoom(e.deltaY>0?1.2:1/1.2);}},{passive:false});
svg.addEventListener("pointerdown",e=>{if(view){drag={x:e.clientX,y:e.clientY,view:[...view],matrix:svg.getScreenCTM().inverse(),moved:false};svg.setPointerCapture(e.pointerId);}});
svg.addEventListener("pointermove",e=>{if(!drag)return;const a=new DOMPoint(drag.x,drag.y).matrixTransform(drag.matrix),b=new DOMPoint(e.clientX,e.clientY).matrixTransform(drag.matrix);if(Math.hypot(e.clientX-drag.x,e.clientY-drag.y)>4)drag.moved=true;if(drag.moved)setView([drag.view[0]+a.x-b.x,drag.view[1]+a.y-b.y,drag.view[2],drag.view[3]]);});
svg.addEventListener("pointerup",e=>{if(drag){const moved=drag.moved;drag=null;if(!moved)selectNear(e.clientX,e.clientY);}});svg.addEventListener("pointercancel",()=>{drag=null;});window.addEventListener("resize",scheduleMap);
applyLanguage();
(async()=>{
  if(location.protocol==="file:"){$("file-help").hidden=false;status("fileStatus",{},true);applyLanguage();return;}
  try{
    const response=await fetch("/api/network");if(!response.ok)throw Error("network");data=await response.json();if(data.ui_version!=="multilingual-places-v1")throw Error("restart old server");
    const buildings=document.createDocumentFragment();
    for(const b of data.buildings)for(const polygon of b.geometry_2d){const d=polygon.map(ring=>ring.map((p,i)=>`${i?"L":"M"}${p[0]},${-p[1]}`).join(" ")+" Z").join(" ");buildings.append(element("path",{d,class:"building-shape","fill-rule":"evenodd"}));}
    $("buildings").append(buildings);$("building-control").hidden=!data.buildings.length;
    syncBuildings();
    const lines=document.createDocumentFragment();
    for(const s of data.segments)lines.append(element("polyline",{points:s.geometry_3d.map(p=>`${p[0]},${-p[1]}`).join(" "),class:"network-line"}));
    $("network").append(lines);fullView=bounds(data.nodes.map(n=>n.point_3d));setView([...fullView]);
    const stamp=data.exposure?.timestamp||new Date().toISOString();$("time").value=new Date(new Date(stamp).getTime()+8*3600000).toISOString().slice(0,16);initialTime=$("time").value;
    $("submit").disabled=false;status("startHint");applyLanguage();
    if(data.shade_map){
      try{
        const response=await fetch("/api/shade");if(!response.ok)throw Error("shade");const shade=await response.json();
        if(shade.network_version!==data.network_version||shade.exposure_version!==data.exposure.exposure_version||shade.timestamp!==data.exposure.timestamp)throw Error("shade version");
        drawShade(shade);
      }catch{status("shadeError",{},true);}
    }
    // Named query links reopen a reproducible preview without exposing node IDs.
    const preset=new URLSearchParams(location.search),from=preset.get("from"),to=preset.get("to");
    if(from&&to&&from.length<=100&&to.length<=100){
      $("origin").value=from;$("destination").value=to;
      const weight=preset.get("alpha");
      if(weight!==null&&weight.trim()!==""&&Number.isFinite(Number(weight))&&Number(weight)>=0)$("alpha").value=String(Number(weight));
      $("query").requestSubmit();
    }
  }catch{data=null;status("loadError",{},true);applyLanguage();}
})();
