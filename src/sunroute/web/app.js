"use strict";
const $ = id => document.getElementById(id), ns = "http://www.w3.org/2000/svg", svg = $("map");
const selections={origin:null,destination:null};
const searches={origin:{serial:0,index:-1,hits:[]},destination:{serial:0,index:-1,hits:[]}};
const i18n=SunrouteI18n;
let savedLanguage;try{savedLanguage=localStorage.getItem("sunroute.language");}catch{}
let language=i18n.chooseLanguage(savedLanguage,navigator.language);
const t=(key,params)=>i18n.translate(language,key,params),placeName=place=>i18n.placeName(place,language);
let data,view,fullView,target="origin",generation=0,controller,drag,frame,resolved,shadeReady=false;
let lastLayout={placed:[],omitted:[]};
let lastResult=null,lastStatus={key:"loading",params:{},error:false},shadeData;
let selectedRoute="candidate";
let shadeLoader;
let timePicker;
const metres=value=>value==null?t("unavailable"):`${Math.round(value)} m`;
const metresExact=value=>value==null?t("unavailable"):`${value.toFixed(1)} m`;
function renderStatus(){
  const params=Object.fromEntries(Object.entries(lastStatus.params).map(([k,v])=>[k,v?.place_id?placeName(v):v]));
  $("status").textContent=lastStatus.key?t(lastStatus.key,params):"";$("status").dataset.error=String(lastStatus.error);
}
function status(key,params={},error=false){lastStatus={key,params,error};renderStatus();}
function syncAlphaUI(){
  const slider=$("alpha-slider");
  const min=Number(slider.min)||0,max=Number(slider.max)||10;
  const raw=Number($("alpha").value);
  const clamped=Number.isFinite(raw)?Math.max(min,Math.min(max,raw)):min;
  slider.value=String(clamped);
  const pct=((clamped-min)/(max-min))*100;
  slider.style.setProperty("--pct",pct.toFixed(1)+"%");
}
function renderSuggestions(role){
  const state=searches[role],list=$(role+"-suggestions");list.replaceChildren();
  for(const[index,place]of state.hits.entries()){
    const button=document.createElement("button");button.type="button";button.id=`${role}-hit-${index}`;button.setAttribute("role","option");button.setAttribute("aria-selected",String(index===state.index));
    const name=document.createElement("strong"),detail=document.createElement("span");
    name.textContent=placeName(place);
    detail.textContent=t(place.kind||"place");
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
  for(const[id,key]of[["zoom-in","zoomIn"],["zoom-out","zoomOut"],["map","mapAria"],["pick-origin","pickOrigin"],["pick-destination","pickDestination"],["swap","swap"],["alpha-slider","alpha"]]){
    const el=$(id);
    if(el){el.setAttribute("aria-label",t(key));if(id.startsWith("pick-")||id==="swap")el.title=t(key);}
  }
  picking(target);renderResult();if(lastResult)drawRoutes();renderStatus();
  if(data){
    $("building-info").textContent=t("buildingInfo",{count:data.buildings.length});
  }
  if(shadeData)$("shade-info").textContent=t(data?.exposure_model?.kind==="horizon"?"horizonShadeInfo":"shadeInfo",{spacing:shadeData.sample_spacing_max_3d_m});timePicker?.sync();scheduleMap();
}
$("language").addEventListener("change",()=>{language=$("language").value;try{localStorage.setItem("sunroute.language",language);}catch{}applyLanguage();});
function element(tag,attrs){const el=document.createElementNS(ns,tag);for(const [k,v]of Object.entries(attrs))el.setAttribute(k,v);return el;}
function bounds(points){
  let x=Infinity,y=Infinity,X=-Infinity,Y=-Infinity;
  for(const p of points){x=Math.min(x,p[0]);X=Math.max(X,p[0]);y=Math.min(y,-p[1]);Y=Math.max(Y,-p[1]);}
  const w=Math.max(X-x,1),h=Math.max(Y-y,1),pad=Math.max(w,h)*.16;
  // Offset slightly right on desktop so full-area framing sits cleanly beside the left floating card.
  const desktopOffset=window.innerWidth>720?w*0.18:0;
  return[x-pad-desktopOffset,y-pad,w+2*pad+desktopOffset,h+2*pad];
}
function routeBounds(points){
  const rect=svg.getBoundingClientRect(),desktop=rect.width>720;
  const sidebar=document.querySelector(".floating-sidebar").getBoundingClientRect();
  const left=desktop?Math.max(24,sidebar.right-rect.left+24):24,right=82,top=76;
  const bottom=($("route-profile").hidden?45:$("route-profile").getBoundingClientRect().height)+38;
  const width=Math.max(120,rect.width-left-right),height=Math.max(120,rect.height-top-bottom);
  let x=Infinity,X=-Infinity,y=Infinity,Y=-Infinity;
  for(const p of points){x=Math.min(x,p[0]);X=Math.max(X,p[0]);y=Math.min(y,-p[1]);Y=Math.max(Y,-p[1]);}
  const mpp=Math.max(.15,(X-x)/width,(Y-y)/height)*1.08;
  return[(x+X)/2-(left+width/2)*mpp,(y+Y)/2-(top+height/2)*mpp,rect.width*mpp,rect.height*mpp];
}
function scheduleMap(){if(frame)cancelAnimationFrame(frame);frame=requestAnimationFrame(()=>{frame=null;renderLabels();markers();});}
function setView(v){view=v;svg.setAttribute("viewBox",v.join(" "));scheduleMap();}
function picking(role){
  target=role;
  $("pick-origin").classList.toggle("picking-active",role==="origin");
  $("pick-destination").classList.toggle("picking-active",role==="destination");
}
function markers(){
  $("markers").replaceChildren();if(!view||!data)return;
  const scale=Math.max(view[2]/Math.max(svg.clientWidth,1),view[3]/Math.max(svg.clientHeight,1));
  for(const[role,color]of[["origin","#186446"],["destination","#cf5248"]]){
    const selection=selections[role],entry=resolved?.[role]?.entry||selection?.suggested_entry;
    const approximate=Boolean(selection?.access_method);
    const p=approximate?selection.point_3d:entry?.point_3d||selection?.point_3d;
    if(approximate&&entry){
      const q=entry.point_3d;
      $("markers").append(element("path",{d:`M${p[0]},${-p[1]}L${q[0]},${-q[1]}`,class:"access-link",stroke:color}));
      $("markers").append(element("circle",{cx:q[0],cy:-q[1],r:scale*4.5,class:"access-node",stroke:color}));
    }
    if(p)$("markers").append(element("circle",{cx:p[0],cy:-p[1],r:scale*7.5,fill:color,class:"marker"}));
  }
}
function invalidate(){
  generation++;controller?.abort();resolved=null;lastResult=null;$("routes").replaceChildren();$("results").hidden=true;
  $("route-profile").hidden=true;$("map-key").hidden=false;
  $("submit").disabled=!data;scheduleMap();status("ready");
}
function hideSuggestions(role){
  $(role+"-suggestions").hidden=true;$(role).setAttribute("aria-expanded","false");$(role).removeAttribute("aria-activedescendant");searches[role].index=-1;searches[role].serial++;
}
function selectPlace(role,place){
  place=data.places.find(p=>p.place_id===place.place_id)||place;
  selections[role]=place;$(role).value=placeName(place);hideSuggestions(role);searches[role].serial++;invalidate();
  if(place.access_method&&!place.suggested_entry)status("noNearbyAccess",{name:placeName(place)},true);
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
document.addEventListener("click",event=>{
  for(const role of["origin","destination"])if(event.target!==$(role)&&!$(role+"-suggestions").contains(event.target))hideSuggestions(role);
  const pop=$("layers-popover"),btn=$("layers-toggle");
  if(!pop.hidden&&!pop.contains(event.target)&&!btn.contains(event.target)){pop.hidden=true;btn.setAttribute("aria-expanded","false");scheduleMap();}
});

$("layers-toggle").addEventListener("click",()=>{
  const pop=$("layers-popover");
  const willOpen=pop.hidden;
  pop.hidden=!willOpen;
  $("layers-toggle").setAttribute("aria-expanded",String(willOpen));
  scheduleMap();
});

$("alpha-slider").addEventListener("input",()=>{
  $("alpha").value=$("alpha-slider").value;
  syncAlphaUI();
});
$("alpha-slider").addEventListener("change",()=>{
  $("alpha").value=$("alpha-slider").value;
  syncAlphaUI();
  invalidate();
});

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
    const matches=[b.name_en,b.name].filter(Boolean).flatMap(name=>names.get(nameKey(name))||[]);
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
  if(zoom>=1.5 && span>=(zoom>=3?12:28))return 49+Math.min(10,span/8);
  return 0;
}
const buildingLabelFont='-apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", system-ui, sans-serif';
const streetLabelFont="system-ui";
function labelStyle(p,landmark,span){
  if(p.kind==="station") return {size:14,weight:700,icon:"",family:buildingLabelFont};
  if(landmark) return {size:span>=85?17:15,weight:750,icon:culture.test(p.name_en)?"▥ ":"",family:buildingLabelFont};
  if(p.kind==="street") return {size:11,weight:500,icon:"",family:streetLabelFont};
  const icon=p.importance<75 && /coffee|café|cafe/i.test(p.name_en)?"☕ ":"";
  return {size:12,weight:550,icon,family:buildingLabelFont};
}
function labelPriority(p){
  if(p.kind==="station") return 110;
  if(p.kind==="footbridge"||p.kind==="subway")return 43;
  if(culture.test(p.name_en)) return 98;
  if(p.importance<75 && amenity.test(p.name_en)) return 42;
  return p.importance;
}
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
  if(language==="en")return place.name_en||building.name_en||placeName(place);
  const chineseName=[place.name,building.name].find(name=>/\p{Script=Han}/u.test(name||""));
  return language==="zh-Hans"?i18n.toSimplified(chineseName):chineseName||"";
}
function facilityIconKind(p){
  return p.kind==="transport"?({FTE:"ferry",BTE:"bus",TST:"tram"}[p.terminal_type]||"transport"):p.kind;
}
function facilityIcon(p){
  const drawing=element("svg",{viewBox:"0 0 24 24","aria-hidden":"true"});
  const paths={
    station:"M12 2V22M3.5 3C4 7.5 7.5 10 12 10S20 7.5 20.5 3M3.5 21C4 16.5 7.5 14 12 14S20 16.5 20.5 21",
    footbridge:"M3 19V11H21V19M7 11V5H17V11M2 19H6M18 19H22M9 7H15M8 15H16",
    subway:"M4 4V9H9V14H14V19H20M15 5H21M18 2V9",
    ferry:"M3 13H21L17 19H7ZM7 13V7H17V13M10 7V3H14V7M3 22Q6 19 9 22Q12 19 15 22Q18 19 21 22",
    bus:"M6 3H18Q20 3 20 5V18H4V5Q4 3 6 3ZM4 11H20M8 6H16M7 15H8M16 15H17M6 18V21M18 18V21",
    tram:"M12 1L16 4L12 7L8 4ZM12 7V9M4 9H20V18H4ZM9 9V15M15 9V15M4 15H20M7 18V20M17 18V20M2 23H22",
    transport:"M5 4H19V20H5ZM9 8H15M12 8V17"
  };
  const kind=facilityIconKind(p);
  drawing.append(element("path",{d:paths[kind]||paths.transport,fill:"none",stroke:"currentColor","stroke-width":kind==="station"?3:1.7,"stroke-linecap":kind==="station"?"butt":"round","stroke-linejoin":"round"}));
  return drawing;
}
function renderLabels(){
  if(!data||!view)return;
  const m=svg.getScreenCTM();if(!m||!m.a)return;
  const rect=svg.getBoundingClientRect(),width=rect.width,height=rect.height,mpp=1/m.a;
  $("routes").style.setProperty("--route-screen-pixel",mpp+"px");
  const zoom=m.a/Math.min(width/fullView[2],height/fullView[3]);
  const project=p=>[m.a*p[0]+m.e-rect.left,-m.d*p[1]+m.f-rect.top];
  const world={x:(rect.left-m.e)/m.a,y:(m.f-rect.bottom)/m.d,w:width/m.a,h:height/m.d};
  const visible=[],buildings=[],matched=new Set(),roads=[];
  const isSelected=p=>Object.values(selections).some(s=>s?.place_id===p.place_id);
  const display=p=>SunrouteLabels.poiDisplay(p,mpp,isSelected(p));
  const showBuildings=$("show-buildings").checked;
  function label(p,screen,{displayName=placeName(p),...extra}={}){
    const style=labelStyle(p,extra.landmark,extra.span);
    if(p.kind==="station"&&mpp>2)style.size=12;
    const name=displayName;
    measure.font=style.weight+" "+style.size+"px "+style.family;
    return {...p,...extra,screen,display_name:name,style,importance:labelPriority(p),selected:Object.values(selections).some(s=>s?.place_id===p.place_id),
      width:Math.ceil(measure.measureText(style.icon+name).width)+4,height:style.size+5};
  }
  for(const f of footprints){
    if(!SunrouteLabels.intersects(world,f.extent))continue;
    const rings=f.rings.map(r=>r.map(project));
    if(showBuildings)buildings.push(rings);
    const p=f.place||{place_id:"outline:"+f.building.building_id,name:f.building.name,name_en:f.building.name_en||"",kind:"building",importance:38};
    if(p.kind==="station"||p.kind==="transport")continue;
    if(mpp>6&&!isSelected(p))continue;
    if(!showBuildings)continue;
    const displayName=footprintLabelName(p,f.building);
    if(!displayName)continue;
    const span=Math.max(f.extent.w,f.extent.h)/mpp;
    const names=[p.name,p.name_en,f.building.name,f.building.name_en].map(nameKey);
    const landmark=p.kind!=="station"&&names.some(name=>overviewBuildings.has(name));
    const item=label(p,project(f.anchor),{rings,landmark,span,displayName,contextOnly:!f.place,allowOutside:true});
    const priority=p.kind==="station"?item.importance:buildingLabelPriority(names,landmark,zoom,span);
    if(priority||item.selected){
      item.importance=priority;
      item.wrap=twoLineLabel(item.display_name,item.style);
      visible.push(item);if(f.place)matched.add(p.place_id);
    }
  }
  for(const p of data.places){
    const pointLabel=p.kind!=="street";
    const facility=["station","transport","footbridge","subway"].includes(p.kind);
    if((matched.has(p.place_id)&&!facility)||p.kind==="street"||!pointLabel)continue;
    const policy=display(p);
    const item=label(p,project(p.point_3d),{poi:facility,poiRadius:policy.size/2,allowBuildingOverlap:facility});
    if(item.selected||(facility?$("show-facilities").checked&&policy.label:zoom>=1.5&&mpp<3))visible.push(item);
  }
  if(mpp<1.8) for(const s of streetSegments){
    if(!SunrouteLabels.intersects(world,s.extent))continue;
    const item=label(s.place,[0,0]),path=streetPath(s.points.map(project),item.width+6);
    if(!path)continue;
    const box=SunrouteLabels.extent(path),pad=item.height/2;
    visible.push({...item,path,importance:55,screen:[box.x+box.w/2,box.y+box.h/2],width:box.w+2*pad,height:box.h+2*pad});
  }
  for(const line of $("routes").querySelectorAll(".route-casing")){

    const points=Array.from(line.points,p=>project([p.x,-p.y]));
    for(let i=1;i<points.length;i++)roads.push([points[i-1],points[i]]);
  }
  const reserved=[];
  for(const sel of [".map-key","#route-profile",".floating-sidebar",".top-right-controls",".bottom-right-controls","#layers-popover"]){
    const el=document.querySelector(sel);
    if(!el)continue;
    const r=el.getBoundingClientRect();
    if(r.width>0&&r.height>0){
      reserved.push({x:r.left-rect.left-4,y:r.top-rect.top-4,w:r.width+8,h:r.height+8});
    }
  }
  const pins=[];
  if($("show-facilities").checked)for(const p of [...data.places].sort((a,b)=>Number(isSelected(b))-Number(isSelected(a))||b.importance-a.importance||a.place_id.localeCompare(b.place_id))){
    if(!["station","transport","subway"].includes(p.kind))continue;
    const policy=display(p);if(!policy.visible)continue;
    const size=policy.size,half=size/2;
    const [x,y]=project(p.point_3d),box={x:x-half,y:y-half,w:size,h:size,markerPlaceId:p.place_id};
    if(x<half||y<half||x>width-half||y>height-half||reserved.some(r=>SunrouteLabels.intersects(r,box)))continue;
    if(!isSelected(p)&&pins.some(pin=>Math.hypot(pin.x-x,pin.y-y)<Math.max(policy.spacing,pin.spacing)))continue;
    pins.push({place:p,box,x,y,spacing:policy.spacing});reserved.push(box);
  }
  for(const role of ["origin","destination"]){
    const point=resolved?.[role]?.entry.point_3d||selections[role]?.point_3d;
    if(point){const [x,y]=project(point);reserved.push({x:x-10,y:y-10,w:20,h:20});}
  }
  const pinIds=new Set(pins.map(pin=>pin.place.place_id));
  const labels=visible.filter(p=>!p.poi||p.kind==="footbridge"||p.selected||pinIds.has(p.place_id));
  lastLayout=SunrouteLabels.layout({width,height,places:labels,roads,buildings,reserved,maxLabels:Math.max(8,Math.ceil(width*height/(mpp>2?16000:mpp>1?10000:6000)))});
  const fragment=document.createDocumentFragment();
  for(const {place:p,box} of pins){
    const pin=document.createElement("button");pin.type="button";pin.className="poi-pin poi-"+facilityIconKind(p);
    if(p.terminal_type)pin.dataset.terminalType=p.terminal_type;
    pin.title=placeName(p);pin.setAttribute("aria-label",placeName(p));pin.dataset.placeId=p.place_id;
    Object.assign(pin.style,{left:box.x+"px",top:box.y+"px",width:box.w+"px",height:box.h+"px",padding:Math.max(2,Math.round(box.w*.14))+"px",borderWidth:(box.w>=32?3:2)+"px"});pin.append(facilityIcon(p));
    pin.onclick=()=>{selectPlace(target,p);picking(target==="origin"?"destination":"origin");};fragment.append(pin);
  }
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
      const drawing=element("svg",{"aria-hidden":"true",width:p.width,height:p.height,viewBox:`0 0 ${p.width} ${p.height}`});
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
function drawRoutes(){
  const layer=$("routes");
  layer.replaceChildren();
  if(!lastResult)return;
  let selectedProfile=null,selectedRuns=[];
  const other=selectedRoute==="candidate"?"baseline":"candidate";
  for(const kind of [other,selectedRoute]){
    const route=lastResult[kind];
    if(route?.status!=="ok")continue;
    const active=kind===selectedRoute;
    const group=element("g",{class:active?"route-active":"route-inactive","data-route":kind});
    const points=route.geometry_3d.map(p=>`${p[0]},${-p[1]}`).join(" ");
    for(const className of ["route-shadow","route-glow","route-rim","route-casing"]){
      group.append(element("polyline",{points,class:className}));
    }
    let profile=lastResult.route_exposure?.[kind],runs=[];
    if(profile&&(profile.network_version!==data.network_version||profile.exposure_version!==route.exposure_version||new Date(profile.timestamp).getTime()!==new Date(route.timestamp).getTime()||profile.length_m<=0))profile=null;
    if(profile){try{runs=SunrouteProfile.runs(profile);}catch{profile=null;}}
    if(runs.length){
      for(const [index,run] of runs.entries()){
        const line=element("polyline",{points:run.geometry_2d.map(p=>`${p[0]},${-p[1]}`).join(" "),class:`route-line route-exposure-piece route-${run.kind}`});
        if(active){
          line.dataset.run=String(index);
          const title=element("title",{});title.textContent=profileRunText(run);line.append(title);
          line.onmouseenter=()=>highlightProfile(index);line.onmouseleave=()=>highlightProfile(null);
        }
        group.append(line);
      }
    }else group.append(element("polyline",{points,class:`route-line ${kind}-line`}));
    layer.append(group);
    if(active){selectedProfile=profile;selectedRuns=runs;}
  }
  renderProfile(selectedProfile,selectedRuns);scheduleMap();
}
function profileRunText(run){return t("profileRange",{kind:t({sunlit:"sunlit",shaded:"profileShade",sheltered:"fixedShelter"}[run.kind]),start:metresExact(run.from_m),end:metresExact(run.to_m),length:metresExact(run.length_m)});}
function highlightProfile(index){for(const el of document.querySelectorAll("[data-run]"))el.classList.toggle("is-highlighted",index!==null&&Number(el.dataset.run)===index);}
function renderProfile(profile,runs){
  $("route-profile").hidden=!profile;$("map-key").hidden=Boolean(profile);if(!profile)return;
  const percent=kind=>new Intl.NumberFormat(language,{maximumFractionDigits:1}).format(100*profile.totals_m[kind]/profile.length_m)+"%";
  const name=t(selectedRoute==="candidate"?"shadeRecommended":"shortest");$("profile-route-name").textContent=name;
  for(const kind of["shaded","sheltered","sunlit"])$("profile-"+kind).textContent=percent(kind);
  const strip=$("profile-strip");strip.replaceChildren();
  strip.setAttribute("aria-label",t("profileSummary",{route:name,shade:percent("shaded"),covered:percent("sheltered"),sun:percent("sunlit"),distance:metresExact(profile.length_m)}));
  for(const[index,run]of runs.entries()){
    const span=document.createElement("span");span.className="profile-run profile-"+run.kind;span.style.width=(100*run.length_m/profile.length_m)+"%";span.dataset.run=String(index);span.title=profileRunText(run);
    span.onmouseenter=()=>highlightProfile(index);span.onmouseleave=()=>highlightProfile(null);strip.append(span);
  }
}
function selectRouteCard(kind){
  selectedRoute=kind;
  $("card-candidate").classList.toggle("selected",kind==="candidate");
  $("card-candidate").setAttribute("aria-pressed",String(kind==="candidate"));
  $("card-baseline").classList.toggle("selected",kind==="baseline");
  $("card-baseline").setAttribute("aria-pressed",String(kind==="baseline"));
  drawRoutes();
}
for(const kind of["candidate","baseline"]){
  const card=$(`card-${kind}`);
  card.addEventListener("click",()=>selectRouteCard(kind));
  card.addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();selectRouteCard(kind);}});
}
function sunShare(route){return route?.sunlit_distance_m==null||!route.distance_m?t("shareUnavailable"):`${(100*route.sunlit_distance_m/route.distance_m).toFixed(1)}%`;}
function shadePct(route){
  if(route?.sunlit_distance_m==null||!route.distance_m)return null;
  return Math.max(0,Math.min(100,Math.round(100*(1-route.sunlit_distance_m/route.distance_m))));
}
function walkTime(route){
  if(!route?.distance_m)return "—";
  const mins=Math.max(1,Math.round(route.distance_m/75));
  return t("walkMinutes",{min:mins});
}
function syncBuildings(){
  const shown=Boolean(data?.buildings?.length)&&$("show-buildings").checked;
  $("buildings").style.display=shown?"":"none";scheduleMap();
}
function syncEnvironment(){
  const shown=Boolean(data?.environment?.features?.length)&&$("show-environment").checked;
  $("environment-layer").style.display=shown?"":"none";
  $("environment-attribution").hidden=!shown;
  scheduleMap();
}
function drawEnvironment(){
  const features=data.environment?.features||[],group=$("environment-layer");group.replaceChildren();
  const order=["water","park","promenade","square","pier","shoreline"];
  for(const kind of order)for(const f of features){
    if(f.kind!==kind)continue;
    const polygon=f.geometry_type==="MultiPolygon";
    const lines=polygon?f.geometry_2d.flat():f.geometry_2d;
    const d=lines.map(line=>line.map((p,i)=>`${i?"L":"M"}${p[0]},${-p[1]}`).join(" ")+(polygon?" Z":"")).join(" ");
    group.append(element("path",{d,class:`environment-shape environment-${kind}`,"fill-rule":"evenodd"}));
  }
  $("environment-control").hidden=!features.length;
  $("environment-attribution").textContent=data.environment?.attribution||"";
  syncEnvironment();
}
function syncShade(){
  const available=shadeReady&&shadeData&&new Date(shadeData.timestamp).getTime()===new Date(queryTime()).getTime();
  $("shade-control").hidden=!available;$("shade-key").hidden=!available||!$("show-shade").checked;
  $("shade-layer").style.display=available&&$("show-shade").checked?"":"none";
}
function drawShade(shade){
  const paths={sunlit:[],shaded:[],sheltered:[]};
  for(const piece of shade.pieces){
    const kind=piece.fixed_cover_source?"sheltered":piece.status;
    if(!Object.hasOwn(paths,kind)||!piece.geometry_2d?.length)continue;
    paths[kind].push(piece.geometry_2d.map((p,i)=>`${i?"L":"M"}${p[0]},${-p[1]}`).join(" "));
  }
  $("shade-layer").replaceChildren();
  for(const [kind,parts] of Object.entries(paths))$("shade-layer").append(element("path",{d:parts.join(" "),class:`shade-line shade-${kind}`}));
  shadeData=shade;$("shade-info").textContent=t(data?.exposure_model?.kind==="horizon"?"horizonShadeInfo":"shadeInfo",{spacing:shade.sample_spacing_max_3d_m});
  shadeReady=true;syncShade();
}
const hkLocal=stamp=>new Date(new Date(stamp).getTime()+8*3600000).toISOString().slice(0,16);
async function loadShade(){
  if(!data.shade_map)return;
  if(!shadeLoader)shadeLoader=new SunrouteShadeLoader({
    fetchFrame:async(timestamp,signal)=>{
      const response=await fetch("/api/shade?timestamp="+encodeURIComponent(timestamp),{signal});
      if(!response.ok)throw Error("shade");return response.json();
    },
    onStart:()=>{shadeReady=false;syncShade();},
    onReady:drawShade,onError:()=>status("shadeError",{},true),
    validate:shade=>{if(shade.network_version!==data.network_version||shade.exposure_version!==data.exposure?.exposure_version)throw Error("shade version");}
  });
  return shadeLoader.load(queryTime());
}
function distanceChange(distance,ratio){
  const value=metresExact(distance);
  return Number.isFinite(ratio)?value+" ("+(ratio*100).toFixed(1)+"%)":value;
}
function renderResult(){
  if(!lastResult)return;
  const b=lastResult.baseline,c=lastResult.candidate,m=lastResult.metrics;
  $("baseline-distance").textContent=metres(b?.distance_m);
  $("candidate-distance").textContent=metres(c?.distance_m);
  $("baseline-time").textContent=walkTime(b);
  $("candidate-time").textContent=walkTime(c);
  $("baseline-sun").textContent=metresExact(b?.sunlit_distance_m);
  $("candidate-sun").textContent=metresExact(c?.sunlit_distance_m);
  $("baseline-share").textContent=sunShare(b);
  $("candidate-share").textContent=sunShare(c);
  const bShade=shadePct(b),cShade=shadePct(c);
  $("baseline-shade-rate").textContent=bShade==null?t("unavailable"):t("shadeRate",{pct:bShade});
  $("candidate-shade-rate").textContent=cShade==null?t("unavailable"):t("shadeRate",{pct:cShade});
  $("baseline-shade-bar").style.width=(bShade??0)+"%";
  $("candidate-shade-bar").style.width=(cShade??0)+"%";
  $("reduction").textContent=t("reduction",{distance:distanceChange(m?.sunlit_reduction_m,m?.sunlit_reduction_ratio)});
  $("detour").textContent=t("detour",{distance:distanceChange(m?.detour_distance_m,m?.detour_ratio)});
}
function show(result){
  lastResult=result;const b=result.baseline,c=result.candidate;resolved=result.endpoints||null;
  selectedRoute="candidate";
  selectRouteCard("candidate");
  $("results").hidden=false;renderResult();
  status(null);
  const points=[...(b?.geometry_3d||[]),...(c?.geometry_3d||[])];for(const p of Object.values(selections).filter(Boolean))points.push(p.point_3d);
  if(points.length)setView(routeBounds(points));else scheduleMap();
}
function queryTime(){const value=$("time").value;if(data?.exposure&&!data.exposure_model&&value===hkLocal(data.exposure.timestamp))return data.exposure.timestamp;return value+(value.length===16?":00":"")+"+08:00";}
function queryError(result){
  if(data?.exposure&&!data.exposure_model&&new Date(queryTime()).getTime()!==new Date(data.exposure.timestamp).getTime()){
    status("timeError",{time:hkLocal(data.exposure.timestamp).replace("T"," ")},true);return;
  }
  status(i18n.strings[result.status]?result.status:"failed",{},true);
}
$("query").addEventListener("submit",async event=>{
  event.preventDefault();if(!data||!$("query").reportValidity())return;
  timePicker.commitTypedClock();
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
for(const id of["time","alpha"])$(id).addEventListener("change",()=>{if(id==="alpha")syncAlphaUI();invalidate();if(id==="time"){syncShade();loadShade();}});
$("alpha").addEventListener("input",syncAlphaUI);
$("show-shade").addEventListener("change",syncShade);
$("show-environment").addEventListener("change",syncEnvironment);
$("show-buildings").addEventListener("change",syncBuildings);
$("show-facilities").addEventListener("change",()=>{svg.classList.toggle("hide-facilities",!$("show-facilities").checked);$("facility-key").hidden=!$("show-facilities").checked;scheduleMap();});
$("pick-origin").onclick=()=>picking("origin");$("pick-destination").onclick=()=>picking("destination");
$("swap").onclick=()=>{
  const a=selections.origin,b=selections.destination,at=$("origin").value,bt=$("destination").value;selections.origin=null;selections.destination=null;$("origin").value=bt;$("destination").value=at;
  if(b)selectPlace("origin",b);if(a)selectPlace("destination",a);invalidate();
};
function zoom(factor){if(!view)return;const[x,y,w,h]=view;setView([x+w*(1-factor)/2,y+h*(1-factor)/2,w*factor,h*factor]);}
$("zoom-in").onclick=()=>zoom(.7);$("zoom-out").onclick=()=>zoom(1/.7);$("reset").onclick=()=>fullView&&setView([...fullView]);
document.querySelector(".map-shell").addEventListener("wheel",e=>{if(view){e.preventDefault();zoom(e.deltaY>0?1.2:1/1.2);}},{passive:false});
svg.addEventListener("pointerdown",e=>{if(view){drag={x:e.clientX,y:e.clientY,view:[...view],matrix:svg.getScreenCTM().inverse(),moved:false,placeId:e.target.closest(".building-shape")?.dataset.placeId};svg.setPointerCapture(e.pointerId);}});
svg.addEventListener("pointermove",e=>{if(!drag)return;const a=new DOMPoint(drag.x,drag.y).matrixTransform(drag.matrix),b=new DOMPoint(e.clientX,e.clientY).matrixTransform(drag.matrix);if(Math.hypot(e.clientX-drag.x,e.clientY-drag.y)>4)drag.moved=true;if(drag.moved)setView([drag.view[0]+a.x-b.x,drag.view[1]+a.y-b.y,drag.view[2],drag.view[3]]);});
svg.addEventListener("pointerup",()=>{const picked=drag&&!drag.moved&&drag.placeId;drag=null;if(picked){const place=data.places.find(p=>p.place_id===picked);if(place){selectPlace(target,place);picking(target==="origin"?"destination":"origin");}}});svg.addEventListener("pointercancel",()=>{drag=null;});window.addEventListener("resize",scheduleMap);
timePicker=new SunrouteDateTimePicker({language:()=>language,translate:t});
syncAlphaUI();
applyLanguage();
(async()=>{
  if(location.protocol==="file:"){$("file-help").hidden=false;status("fileStatus",{},true);applyLanguage();return;}
  const openedAt=new Date();
  try{
    const response=await fetch("/api/network");if(!response.ok)throw Error("network");data=await response.json();if(data.ui_version!=="multilingual-places-v1")throw Error("restart old server");
    indexMapLabels();drawEnvironment();
    const buildings=document.createDocumentFragment();
    const buildingPlaces=new Map(footprints.filter(f=>f.place).map(f=>[f.building.building_id,f.place.place_id]));
    for(const b of data.buildings)for(const polygon of b.geometry_2d){const d=polygon.map(ring=>ring.map((p,i)=>`${i?"L":"M"}${p[0]},${-p[1]}`).join(" ")+" Z").join(" ");const shape=element("path",{d,class:"building-shape","fill-rule":"evenodd"});const pid=buildingPlaces.get(b.building_id);if(pid)shape.dataset.placeId=pid;buildings.append(shape);}
    $("buildings").append(buildings);$("building-control").hidden=!data.buildings.length;
    syncBuildings();
    const lines=document.createDocumentFragment();
    for(const s of data.segments)lines.append(element("polyline",{points:s.geometry_3d.map(p=>`${p[0]},${-p[1]}`).join(" "),class:`network-line facility-${s.facility_type||"ordinary"}${s.fixed_cover_source?" fixed-covered":""}`}));
    $("network").append(lines);fullView=bounds(data.nodes.map(n=>n.point_3d));setView([...fullView]);
    const fixedTimestamp=data.exposure_model?.kind==="horizon"?null:data.exposure?.timestamp;
    $("time").value=hkLocal(fixedTimestamp??openedAt);
    $("time-toggle").disabled=false;
    $("submit").disabled=false;status(null);applyLanguage();
    await loadShade();
    const preset=new URLSearchParams(location.search),from=preset.get("from"),to=preset.get("to");
    if(from&&to&&from.length<=100&&to.length<=100){
      $("origin").value=from;$("destination").value=to;
      const weight=preset.get("alpha");
      if(weight!==null&&weight.trim()!==""&&Number.isFinite(Number(weight))&&Number(weight)>=0){$("alpha").value=String(Number(weight));syncAlphaUI();}
    }
  }catch{data=null;status("loadError",{},true);applyLanguage();}
})();
