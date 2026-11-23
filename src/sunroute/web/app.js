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
let lastResult=null,lastStatus={key:"loading",params:{},error:false},shadeData;
const metres=value=>value==null?t("unavailable"):`${value.toFixed(2)} m`;
function renderStatus(){
  const params=Object.fromEntries(Object.entries(lastStatus.params).map(([k,v])=>[k,v?.place_id?placeName(v):v]));
  $("status").textContent=lastStatus.key?t(lastStatus.key,params):"";$("status").dataset.error=String(lastStatus.error);
}
function status(key,params={},error=false){lastStatus={key,params,error};renderStatus();}
function renderSuggestions(role){
  const state=searches[role],list=$(role+"-suggestions");list.replaceChildren();
  for(const[index,place]of state.hits.entries()){
    const button=document.createElement("button");button.type="button";button.id=`${role}-hit-${index}`;button.setAttribute("role","option");button.setAttribute("aria-selected",String(index===state.index));
    const name=document.createElement("strong"),detail=document.createElement("span");name.textContent=placeName(place);detail.textContent=`${t(place.kind||"place")} · ${language==="en"?place.name:place.name_en||placeName(place)}`;
    button.append(name,detail);button.onclick=()=>selectPlace(role,place);list.append(button);
  }
  if(!state.hits.length){const p=document.createElement("p");p.textContent=t("noPlaces");list.append(p);}
}
function applyLanguage(){
  document.documentElement.lang=language;document.title=t("title");$("language").value=language;
  document.querySelectorAll("[data-i18n]").forEach(el=>el.textContent=t(el.dataset.i18n));
  for(const[role,key]of[["origin","originPlaceholder"],["destination","destinationPlaceholder"]]){
    $(role).placeholder=t(key);
    if(selections[role])$(role).value=placeName(selections[role]);renderSuggestions(role);
  }
  for(const[id,key]of[["zoom-in","zoomIn"],["zoom-out","zoomOut"],["map","mapAria"]])$(id).setAttribute("aria-label",t(key));
  picking(target);renderResult();renderStatus();
  if(data){
    $("building-info").textContent=t("buildingInfo",{count:data.buildings.length});
  }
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
function picking(role){target=role;}
function markers(){
  $("markers").replaceChildren();if(!view||!data)return;
  const scale=Math.max(view[2]/Math.max(svg.clientWidth,1),view[3]/Math.max(svg.clientHeight,1));
  for(const[role,color]of[["origin","#205944"],["destination","#b46034"]]){
    const p=resolved?.[role]?.entry.point_3d||selections[role]?.point_3d;
    if(p)$("markers").append(element("circle",{cx:p[0],cy:-p[1],r:scale*7,fill:color,class:"marker"}));
  }
}
function invalidate(){
  generation++;controller?.abort();resolved=null;lastResult=null;$("routes").replaceChildren();$("results").hidden=true;
  $("submit").disabled=!data;scheduleMap();status("ready");
}
function hideSuggestions(role){
  $(role+"-suggestions").hidden=true;$(role).setAttribute("aria-expanded","false");$(role).removeAttribute("aria-activedescendant");searches[role].index=-1;searches[role].serial++;
}
function selectPlace(role,place){
  place=data.places.find(p=>p.place_id===place.place_id)||place;
  selections[role]=place;$(role).value=placeName(place);hideSuggestions(role);searches[role].serial++;invalidate();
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
  if(exact.length===1){selectPlace(role,exact[0]);return true;}
  await suggestions(role);status(exact.length>1?"ambiguous":"chooseSuggestion",{},true);return false;
}
for(const role of["origin","destination"]){
  let timer;
  $(role).addEventListener("input",()=>{selections[role]=null;searches[role].serial++;invalidate();clearTimeout(timer);timer=setTimeout(()=>suggestions(role),140);});
  $(role).addEventListener("focus",()=>{if(!selections[role])suggestions(role);});
  $(role).addEventListener("keydown",event=>{
    const state=searches[role],list=$(role+"-suggestions");
    if(event.key==="Escape"){hideSuggestions(role);return;}
    if(["ArrowDown","ArrowUp"].includes(event.key)&&!list.hidden&&state.hits.length){
      event.preventDefault();state.index=(state.index+(event.key==="ArrowDown"?1:-1)+state.hits.length)%state.hits.length;
      [...list.children].forEach((el,i)=>el.setAttribute("aria-selected",String(i===state.index)));$(role).setAttribute("aria-activedescendant",`${role}-hit-${state.index}`);list.children[state.index].scrollIntoView({block:"nearest"});
    }else if(event.key==="Enter"&&!list.hidden&&state.index>=0){event.preventDefault();selectPlace(role,state.hits[state.index]);}
  });
}
document.addEventListener("click",event=>{for(const role of["origin","destination"])if(event.target!==$(role)&&!$(role+"-suggestions").contains(event.target))hideSuggestions(role);});

let footprints=[], streetSegments=[];
const nameKey=text=>(text||"").trim().toLowerCase();
const culture=/tai kwun|police married quarters|^pmq$|heritage|museum/i;
const amenity=/lavatory|toilet|public convenience|coffee|café|cafe|library|clinic/i;
function indexMapLabels(){
  const ids=new Map(data.places.map(p=>[p.place_id,p]));
  const names=new Map();
  for(const p of data.places.filter(p=>p.kind!=="street"))
    for(const n of [p.name,p.name_en].filter(Boolean)){
      const key=nameKey(n); if(!names.has(key))names.set(key,[]); names.get(key).push(p);
    }
  footprints=[];
  for(const b of data.buildings) for(const rings of b.geometry_2d){
    const anchor=SunrouteLabels.interior(rings);
    if(!anchor) continue;
    const matches=names.get(nameKey(b.name_en))||names.get(nameKey(b.name))||[];
    const place=ids.get("building:"+b.building_id)||matches.find(p=>Math.hypot(p.point_3d[0]-anchor[0],p.point_3d[1]-anchor[1])<65);
    footprints.push({rings,anchor,extent:SunrouteLabels.extent(rings[0]),place,building:b});
  }
  streetSegments=data.segments.filter(s=>ids.has(s.street_id)).map(s=>({points:s.geometry_3d,place:ids.get(s.street_id),extent:SunrouteLabels.extent(s.geometry_3d)}));
}
// Use recognised landmarks with matching outlines in the pilot area.
const overviewBuildings=new Set([
  "ifc", "international finance centre", "ifc mall (hong kong station)",
  "one international finance centre", "two international finance centre",
  "exchange square", "one exchange square",
  "central market", "tai kwun", "barrack block", "pmq", "police married quarters",
  "hsbc main building", "bank of china tower", "city hall",
]);
const neighbourhoodBuildings=/\b(mall|shopping centre|market|museum|library|clinic|post office|police station|government offices|church|public toilet|court)\b/i;
function buildingLabelPriority(names,landmark,zoom,span){
  if(landmark)return 104;
  if(zoom>=1.4 && names.some(name=>neighbourhoodBuildings.test(name)))return 74;
  if(zoom>=2.5 && span>=(zoom>=4?8:24))return 49+Math.min(10,span/8);
  return 0;
}
const buildingLabelFont='system-ui, "Microsoft YaHei", sans-serif';
const streetLabelFont="system-ui";
function labelStyle(p,landmark,span){
  if(p.kind==="station") return {size:14,weight:700,icon:"Ⓜ ",family:buildingLabelFont};
  if(landmark) return {size:span>=85?17:15,weight:750,icon:culture.test(p.name_en)?"▥ ":"",family:buildingLabelFont};
  if(p.kind==="street") return {size:11,weight:500,icon:"",family:streetLabelFont};
  const icon=p.importance<75 && /coffee|café|cafe/i.test(p.name_en)?"☕ ":"";
  return {size:12,weight:550,icon,family:buildingLabelFont};
}
function labelPriority(p){
  if(p.kind==="station") return 110;
  if(culture.test(p.name_en)) return 98;
  if(p.importance<75 && amenity.test(p.name_en)) return 42;
  return p.importance;
}
// Clip a name-sized section around the middle of the actual walking geometry.
function streetPath(points,length){
  const distances=[0];
  for(let i=1;i<points.length;i++) distances.push(distances[i-1]+Math.hypot(points[i][0]-points[i-1][0],points[i][1]-points[i-1][1]));
  const total=distances.at(-1);
  if(total<length) return null;
  const start=(total-length)/2,end=start+length,path=[];
  for(let i=1;i<points.length;i++){
    const a=distances[i-1],b=distances[i];
    if(b<=start||a>=end||b===a) continue;
    const point=d=>points[i-1].map((v,k)=>v+(points[i][k]-v)*(d-a)/(b-a));
    if(!path.length)path.push(point(Math.max(start,a)));
    path.push(point(Math.min(end,b)));
  }
  if(path.length<2 || Math.hypot(path.at(-1)[0]-path[0][0],path.at(-1)[1]-path[0][1])<length*.88) return null;
  return path[0][0]>path.at(-1)[0]?path.reverse():path;
}
const measure=document.createElement("canvas").getContext("2d");
// Keep words intact in English; Chinese names may wrap between characters.
function twoLineLabel(name,style){
  const words=name.includes(" ")?name.trim().split(/\s+/):Array.from(name);
  if(words.length<2 || (!name.includes(" ") && !/[\u3400-\u9fff]/u.test(name)))return null;
  const joiner=name.includes(" ")?" ":"";
  let best=null;
  for(let i=1;i<words.length;i++){
    const lines=[style.icon+words.slice(0,i).join(joiner),words.slice(i).join(joiner)];
    const width=Math.ceil(Math.max(...lines.map(line=>measure.measureText(line).width)))+4;
    if(!best || width<best.width)best={lines,width,height:Math.ceil(style.size*2.24)+3};
  }
  return best;
}
function footprintLabelName(place,building){
  if(language!=="zh-Hans")return placeName(place);
  // The routing catalog and the building outline can have different source names.
  const chineseName=[place.name,building.name].find(name=>/\p{Script=Han}/u.test(name||""));
  return chineseName?i18n.toSimplified(chineseName):"";
}
function renderLabels(){
  if(!data||!view)return;
  const m=svg.getScreenCTM();if(!m||!m.a)return;
  const rect=svg.getBoundingClientRect(),width=rect.width,height=rect.height,mpp=1/m.a;
  const zoom=m.a/Math.min(width/fullView[2],height/fullView[3]);
  const project=p=>[m.a*p[0]+m.e-rect.left,-m.d*p[1]+m.f-rect.top];
  const world={x:(rect.left-m.e)/m.a,y:(m.f-rect.bottom)/m.d,w:width/m.a,h:height/m.d};
  const visible=[],buildings=[],matched=new Set(),roads=[];
  const showBuildings=$("show-buildings").checked;
  function label(p,screen,{displayName=placeName(p),...extra}={}){
    const style=labelStyle(p,extra.landmark,extra.span);
    const name=displayName;
    measure.font=style.weight+" "+style.size+"px "+style.family;
    return {...p,...extra,screen,display_name:name,style,importance:labelPriority(p),selected:Object.values(selections).some(s=>s?.place_id===p.place_id),
      width:Math.ceil(measure.measureText(style.icon+name).width)+4,height:style.size+5};
  }
  for(const f of footprints){
    if(!SunrouteLabels.intersects(world,f.extent))continue;
    const rings=f.rings.map(r=>r.map(project));
    buildings.push(rings);
    const p=f.place||{place_id:"outline:"+f.building.building_id,name:f.building.name,name_en:f.building.name_en||"",kind:"building",importance:38};
    if(f.place)matched.add(p.place_id);
    if(!showBuildings)continue;
    const displayName=footprintLabelName(p,f.building);
    if(!displayName)continue;
    const span=Math.max(f.extent.w,f.extent.h)/mpp;
    const names=[p.name,p.name_en,f.building.name,f.building.name_en].map(nameKey);
    const landmark=p.kind!=="station"&&names.some(name=>overviewBuildings.has(name));
    const item=label(p,project(f.anchor),{rings,landmark,span,displayName,contextOnly:!f.place});
    const priority=p.kind==="station"?item.importance:buildingLabelPriority(names,landmark,zoom,span);
    if(priority||item.selected){
      item.importance=priority;
      item.wrap=twoLineLabel(item.display_name,item.style);
      visible.push(item);
    }
  }
  for(const p of data.places){
    // Buildings and sites need an identified outline. A station may instead
    // use its transit position, and the artificial map has no building layer.
    const pointLabel=p.kind==="station"||data.artificial_geometry;
    if(matched.has(p.place_id)||p.kind==="street"||!pointLabel)continue;
    const item=label(p,project(p.point_3d));
    if(item.selected||item.importance>=(mpp>2?70:mpp>1?50:0))visible.push(item);
  }
  if(mpp<1.8) for(const s of streetSegments){
    if(!SunrouteLabels.intersects(world,s.extent))continue;
    const item=label(s.place,[0,0]),path=streetPath(s.points.map(project),item.width+6);
    if(!path)continue;
    const box=SunrouteLabels.extent(path),pad=item.height/2;
    visible.push({...item,path,importance:55,screen:[box.x+box.w/2,box.y+box.h/2],width:box.w+2*pad,height:box.h+2*pad});
  }
  for(const line of $("routes").children){
    const points=Array.from(line.points,p=>project([p.x,-p.y]));
    for(let i=1;i<points.length;i++)roads.push([points[i-1],points[i]]);
  }
  const legend=document.querySelector(".map-key").getBoundingClientRect();
  const reserved=[{x:legend.left-rect.left-3,y:legend.top-rect.top-3,w:legend.width+6,h:legend.height+6}];
  for(const role of ["origin","destination"]){
    const point=resolved?.[role]?.entry.point_3d||selections[role]?.point_3d;
    if(point){const [x,y]=project(point);reserved.push({x:x-9,y:y-9,w:18,h:18});}
  }
  lastLayout=SunrouteLabels.layout({width,height,places:visible,roads,buildings,reserved,maxLabels:Math.max(8,Math.ceil(width*height/(mpp>2?16000:mpp>1?10000:6000)))});
  const fragment=document.createDocumentFragment();
  for(const p of lastLayout.placed){
    const el=document.createElement(p.contextOnly?"span":"button");
    el.className="place-label "+p.kind;
    if(p.landmark)el.classList.add("landmark-label");
    el.title=p.display_name;
    if(!p.contextOnly){
      el.type="button";el.dataset.placeId=p.place_id;el.setAttribute("aria-label",p.display_name);
      el.onclick=()=>{selectPlace(target,p);picking(target==="origin"?"destination":"origin");};
    }
    Object.assign(el.style,{left:(p.box.x+(p.box.w-p.width)/2)+"px",top:(p.box.y+(p.box.h-p.height)/2)+"px",width:p.width+"px",height:p.height+"px",fontSize:p.style.size+"px",fontWeight:p.style.weight,fontFamily:p.style.family});
    if(p.angle)el.style.transform="rotate("+p.angle+"rad)";
    if(p.path){
      const drawing=element("svg",{"aria-hidden":"true"});
      const id="street-path-"+fragment.childElementCount;
      const d=p.path.map(([x,y],i)=>(i?"L":"M")+(x-p.box.x)+","+(y-p.box.y)).join(" ");
      drawing.append(element("path",{id,d,fill:"none"}));
      const text=element("text",{"text-anchor":"middle",dy:"0.32em"});
      const along=element("textPath",{href:"#"+id,startOffset:"50%"});
      along.textContent=p.display_name;text.append(along);drawing.append(text);el.append(drawing);
    }else if(p.lines){
      for(const line of p.lines){const row=document.createElement("span");row.textContent=line;el.append(row);}
    }else el.textContent=p.style.icon+p.display_name;
    fragment.append(el);
  }
  $("place-labels").replaceChildren(fragment);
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
  const paths={sunlit:[],shaded:[]};
  for(const piece of shade.pieces){
    if(!Object.hasOwn(paths,piece.status)||!piece.geometry_2d?.length)continue;
    paths[piece.status].push(piece.geometry_2d.map((p,i)=>`${i?"L":"M"}${p[0]},${-p[1]}`).join(" "));
  }
  $("shade-layer").replaceChildren();
  for(const [kind,parts] of Object.entries(paths))$("shade-layer").append(element("path",{d:parts.join(" "),class:`shade-line shade-${kind}`}));
  shadeData=shade;$("shade-info").textContent=t("shadeInfo",{spacing:shade.sample_spacing_max_3d_m});
  shadeReady=true;syncShade();
}
function distanceChange(distance,ratio){
  const value=metres(distance);
  return Number.isFinite(ratio)?value+" ("+(ratio*100).toFixed(1)+"%)":value;
}
function renderResult(){
  if(!lastResult)return;
  const b=lastResult.baseline,c=lastResult.candidate,m=lastResult.metrics;
  $("baseline-distance").textContent=metres(b?.distance_m);$("candidate-distance").textContent=metres(c?.distance_m);$("baseline-sun").textContent=metres(b?.sunlit_distance_m);$("candidate-sun").textContent=metres(c?.sunlit_distance_m);
  $("baseline-share").textContent=sunShare(b);$("candidate-share").textContent=sunShare(c);
  $("reduction").textContent=t("reduction",{distance:distanceChange(m?.sunlit_reduction_m,m?.sunlit_reduction_ratio)});
  $("detour").textContent=t("detour",{distance:distanceChange(m?.detour_distance_m,m?.detour_ratio)});
}
function show(result){
  lastResult=result;const b=result.baseline,c=result.candidate;resolved=result.endpoints||null;
  $("routes").replaceChildren();draw(b,"baseline-line");draw(c,"candidate-line");$("results").hidden=false;renderResult();
  status(null);
  const points=[...(b?.geometry_3d||[]),...(c?.geometry_3d||[])];for(const p of Object.values(selections).filter(Boolean))points.push(p.point_3d);
  if(points.length)setView(bounds(points));else scheduleMap();
}
function queryTime(){const value=$("time").value;if(data.exposure&&value===initialTime)return data.exposure.timestamp;return value+(value.length===16?":00":"")+"+08:00";}
function queryError(result){
  if(data?.exposure&&new Date(queryTime()).getTime()!==new Date(data.exposure.timestamp).getTime()){
    status("timeError",{time:initialTime.replace("T"," ")},true);return;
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
      const body={network_version:data.network_version,origin_place:selections.origin.place_id,destination_place:selections.destination.place_id,timestamp:queryTime(),alpha:Number($("alpha").value),mode:"development",unknown_policy:"exclude"};
      const response=await fetch("/api/compare",{method:"POST",headers:{"Content-Type":"application/json"},signal:controller.signal,body:JSON.stringify(body)});
      const result=await response.json();if(version!==generation)return;if(response.ok&&result.status==="ok")show(result);else queryError(result);
    }finally{if(version===generation)$("submit").disabled=false;}
  }catch(error){if(error.name!=="AbortError")status("connectionError",{},true);}
});
for(const id of["time","alpha"])$(id).addEventListener("change",()=>{invalidate();if(id==="time")syncShade();});
$("show-shade").addEventListener("change",syncShade);
$("show-buildings").addEventListener("change",syncBuildings);
$("pick-origin").onclick=()=>picking("origin");$("pick-destination").onclick=()=>picking("destination");
$("swap").onclick=()=>{
  const a=selections.origin,b=selections.destination,at=$("origin").value,bt=$("destination").value;selections.origin=null;selections.destination=null;$("origin").value=bt;$("destination").value=at;
  if(b)selectPlace("origin",b);if(a)selectPlace("destination",a);invalidate();
};
function zoom(factor){if(!view)return;const[x,y,w,h]=view;setView([x+w*(1-factor)/2,y+h*(1-factor)/2,w*factor,h*factor]);}
$("zoom-in").onclick=()=>zoom(.7);$("zoom-out").onclick=()=>zoom(1/.7);$("reset").onclick=()=>fullView&&setView([...fullView]);
document.querySelector(".map-shell").addEventListener("wheel",e=>{if(view){e.preventDefault();zoom(e.deltaY>0?1.2:1/1.2);}},{passive:false});
svg.addEventListener("pointerdown",e=>{if(view){drag={x:e.clientX,y:e.clientY,view:[...view],matrix:svg.getScreenCTM().inverse(),moved:false};svg.setPointerCapture(e.pointerId);}});
svg.addEventListener("pointermove",e=>{if(!drag)return;const a=new DOMPoint(drag.x,drag.y).matrixTransform(drag.matrix),b=new DOMPoint(e.clientX,e.clientY).matrixTransform(drag.matrix);if(Math.hypot(e.clientX-drag.x,e.clientY-drag.y)>4)drag.moved=true;if(drag.moved)setView([drag.view[0]+a.x-b.x,drag.view[1]+a.y-b.y,drag.view[2],drag.view[3]]);});
svg.addEventListener("pointerup",()=>{drag=null;});svg.addEventListener("pointercancel",()=>{drag=null;});window.addEventListener("resize",scheduleMap);
applyLanguage();
(async()=>{
  if(location.protocol==="file:"){$("file-help").hidden=false;status("fileStatus",{},true);applyLanguage();return;}
  try{
    const response=await fetch("/api/network");if(!response.ok)throw Error("network");data=await response.json();if(data.ui_version!=="multilingual-places-v1")throw Error("restart old server");
    indexMapLabels();
    const buildings=document.createDocumentFragment();
    for(const b of data.buildings)for(const polygon of b.geometry_2d){const d=polygon.map(ring=>ring.map((p,i)=>`${i?"L":"M"}${p[0]},${-p[1]}`).join(" ")+" Z").join(" ");buildings.append(element("path",{d,class:"building-shape","fill-rule":"evenodd"}));}
    $("buildings").append(buildings);$("building-control").hidden=!data.buildings.length;
    syncBuildings();
    const lines=document.createDocumentFragment();
    for(const s of data.segments)lines.append(element("polyline",{points:s.geometry_3d.map(p=>`${p[0]},${-p[1]}`).join(" "),class:"network-line"}));
    $("network").append(lines);fullView=bounds(data.nodes.map(n=>n.point_3d));setView([...fullView]);
    const stamp=data.exposure?.timestamp||new Date().toISOString();$("time").value=new Date(new Date(stamp).getTime()+8*3600000).toISOString().slice(0,16);initialTime=$("time").value;
    $("submit").disabled=false;status(null);applyLanguage();
    if(data.shade_map){
      try{
        const response=await fetch("/api/shade");if(!response.ok)throw Error("shade");const shade=await response.json();
        if(shade.network_version!==data.network_version||shade.exposure_version!==data.exposure.exposure_version||shade.timestamp!==data.exposure.timestamp)throw Error("shade version");
        drawShade(shade);
      }catch{status("shadeError",{},true);}
    }
    // Named links can prefill the form. The user starts the comparison.
    const preset=new URLSearchParams(location.search),from=preset.get("from"),to=preset.get("to");
    if(from&&to&&from.length<=100&&to.length<=100){
      $("origin").value=from;$("destination").value=to;
      const weight=preset.get("alpha");
      if(weight!==null&&weight.trim()!==""&&Number.isFinite(Number(weight))&&Number(weight)>=0)$("alpha").value=String(Number(weight));
    }
  }catch{data=null;status("loadError",{},true);applyLanguage();}
})();
