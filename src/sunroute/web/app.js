"use strict";
const $ = id => document.getElementById(id), ns = "http://www.w3.org/2000/svg", svg = $("map");
const selections={origin:null,destination:null};
const searches={origin:{serial:0,index:-1,hits:[]},destination:{serial:0,index:-1,hits:[]}};
const kindName={station:"港铁车站",transport:"交通设施",site:"地标 / 场所",building:"建筑",street:"街道"};
const messages={no_path:"当前接入位置与开放规则下没有可用路线，可尝试更换接入位置。",endpoint_unmatched:"地点或接入位置不可用，请重新选择。",exposure_unavailable:"暴露数据不完整，无法正式比较。",invalid_input:"查询参数或暴露快照不匹配。"};
let data,view,fullView,initialTime,target="origin",generation=0,controller,drag,frame,resolved,shadeReady=false;
let lastLayout={placed:[],omitted:[]};
const metres=value=>value==null?"未提供":`${value.toFixed(2)} m`;
function status(text,error=false){$("status").textContent=text;$("status").dataset.error=String(error);}
function element(tag,attrs){const el=document.createElementNS(ns,tag);for(const [k,v]of Object.entries(attrs))el.setAttribute(k,v);return el;}
function bounds(points){
  let x=Infinity,y=Infinity,X=-Infinity,Y=-Infinity;
  for(const p of points){x=Math.min(x,p[0]);X=Math.max(X,p[0]);y=Math.min(y,-p[1]);Y=Math.max(Y,-p[1]);}
  const pad=Math.max(X-x,Y-y,1)*.14;return[x-pad,y-pad,Math.max(X-x,1)+2*pad,Math.max(Y-y,1)+2*pad];
}
function scheduleMap(){if(frame)cancelAnimationFrame(frame);frame=requestAnimationFrame(()=>{frame=null;renderLabels();markers();});}
function setView(v){view=v;svg.setAttribute("viewBox",v.join(" "));scheduleMap();}
function picking(role){target=role;$("pick-state").textContent=`点击地图地名选择${role==="origin"?"起点":"终点"}`;}
function chips(){
  $("selected-places").replaceChildren();
  for(const role of ["origin","destination"]){
    const place=selections[role];if(!place)continue;
    const button=document.createElement("button");button.type="button";button.textContent=`${role==="origin"?"起点":"终点"} · ${place.name}`;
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
  generation++;controller?.abort();resolved=null;$("routes").replaceChildren();$("results").hidden=true;$("candidates").hidden=true;
  $("submit").disabled=!data;chips();scheduleMap();status("选择地点与时间后比较路线。");
}
function hideSuggestions(role){
  $(role+"-suggestions").hidden=true;$(role).setAttribute("aria-expanded","false");$(role).removeAttribute("aria-activedescendant");searches[role].index=-1;searches[role].serial++;
}
async function selectPlace(role,place){
  selections[role]=place;$(role).value=place.name;hideSuggestions(role);searches[role].serial++;invalidate();
  const revision=searches[role].entryRevision=(searches[role].entryRevision||0)+1;
  const select=$(role+"-entry");select.replaceChildren(new Option("自动选择可用接入位置",""));$(role+"-access").hidden=false;
  try{
    const response=await fetch("/api/place?place_id="+encodeURIComponent(place.place_id));if(!response.ok)throw Error("place");
    const detail=await response.json();if(selections[role]?.place_id!==place.place_id||searches[role].entryRevision!==revision)return;
    for(const entry of detail.entries)select.append(new Option(entry.label,entry.entry_id));
  }catch{if(selections[role]?.place_id===place.place_id)status("接入位置列表暂不可用，仍可尝试自动接入。",true);}
}
async function suggestions(role){
  const state=searches[role],serial=++state.serial,query=$(role).value.trim();
  try{
    const response=await fetch("/api/places?q="+encodeURIComponent(query));if(!response.ok)throw Error("search");
    const result=await response.json();if(serial!==state.serial)return;
    state.hits=result.places;state.index=-1;const list=$(role+"-suggestions");list.replaceChildren();
    for(const[index,place]of state.hits.entries()){
      const button=document.createElement("button");button.type="button";button.id=`${role}-hit-${index}`;button.setAttribute("role","option");button.setAttribute("aria-selected","false");
      const name=document.createElement("strong"),detail=document.createElement("span");name.textContent=place.name;detail.textContent=`${kindName[place.kind]||"地点"} · ${place.name_en||place.name}`;
      button.append(name,detail);button.onclick=()=>selectPlace(role,place);list.append(button);
    }
    if(!state.hits.length){const p=document.createElement("p");p.textContent="未找到地点，请尝试中文、英文或其他名称。";list.append(p);}
    list.hidden=false;$(role).setAttribute("aria-expanded","true");
  }catch{if(serial===state.serial)status("地点搜索暂不可用，请检查本地服务。",true);}
}
async function ensureSelection(role){
  if(selections[role]&&$(role).value===selections[role].name)return true;
  const query=$(role).value.trim(),response=await fetch("/api/places?q="+encodeURIComponent(query));if(!response.ok)throw Error("search");
  const result=await response.json();if($(role).value.trim()!==query)return false;
  const exact=result.places.filter(p=>p.exact_match);
  if(exact.length===1){await selectPlace(role,exact[0]);return true;}
  await suggestions(role);status(exact.length>1?"有多个同名地点，请从建议中选择。":"请从搜索建议中选择一个明确地点。",true);return false;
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
  const visible=data.places.filter(p=>p.importance>=threshold||selected.has(p.place_id)).map(p=>({...p,screen:project(p.point_3d),width:Math.min(184,Math.ceil(ctx.measureText(p.name).width)+12),height:24,selected:selected.has(p.place_id)}));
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
    const button=document.createElement("button");button.type="button";button.className="place-label "+p.kind;button.textContent=p.name;button.title=[p.name,p.name_en].filter(Boolean).join(" / ");button.dataset.placeId=p.place_id;
    for(const[k,v]of Object.entries({left:p.box.x,top:p.box.y,width:p.box.w,height:p.box.h}))button.style[k]=v+"px";
    button.onclick=()=>{selectPlace(target,p);picking(target==="origin"?"destination":"origin");};$("place-labels").append(button);
    const q=new DOMPoint(rect.left+p.box.x+p.box.w/2,rect.top+p.box.y+p.box.h/2).matrixTransform(matrix.inverse());
    $("label-leaders").append(element("line",{x1:p.point_3d[0],y1:-p.point_3d[1],x2:q.x,y2:q.y,class:"label-leader"}));
  }
  $("label-note").textContent=`${lastLayout.placed.length} 个地名 · 放大查看更详细地点；搜索可查找全部 ${data.places.length} 个地点。`;
}
function selectNear(clientX,clientY){
  if(!data)return;const matrix=svg.getScreenCTM(),hits=[];
  for(const place of data.places){const p=new DOMPoint(place.point_3d[0],-place.point_3d[1]).matrixTransform(matrix),d=Math.hypot(p.x-clientX,p.y-clientY);if(d<16)hits.push([d,place]);}
  hits.sort((a,b)=>a[0]-b[0]||b[1].importance-a[1].importance);
  if(!hits.length){status("请点击地图地名，或输入地点搜索。");return;}
  if(hits.length===1){selectPlace(target,hits[0][1]);picking(target==="origin"?"destination":"origin");return;}
  $("candidate-list").replaceChildren();
  for(const[,place]of hits){const b=document.createElement("button");b.type="button";b.textContent=place.name;b.onclick=()=>{selectPlace(target,place);picking(target==="origin"?"destination":"origin");};$("candidate-list").append(b);}
  $("candidates").hidden=false;
}
function draw(route,className){if(route?.status==="ok")$("routes").append(element("polyline",{points:route.geometry_3d.map(p=>`${p[0]},${-p[1]}`).join(" "),class:`route-line ${className}`}));}
function sunShare(route){return route?.sunlit_distance_m==null||!route.distance_m?"比例未提供":`${(100*route.sunlit_distance_m/route.distance_m).toFixed(1)}%`;}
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
  $("shade-info").textContent=`${shade.sample_spacing_max_3d_m} m 取样 · 固定时刻模型`;
  shadeReady=true;syncShade();
}
function show(result){
  const b=result.baseline,c=result.candidate,m=result.metrics;resolved=result.endpoints||null;
  $("routes").replaceChildren();draw(b,"baseline-line");draw(c,"candidate-line");$("results").hidden=false;
  $("baseline-distance").textContent=metres(b?.distance_m);$("candidate-distance").textContent=metres(c?.distance_m);$("baseline-sun").textContent=metres(b?.sunlit_distance_m);$("candidate-sun").textContent=metres(c?.sunlit_distance_m);
  $("baseline-share").textContent=sunShare(b);$("candidate-share").textContent=sunShare(c);
  $("reduction").textContent=m?.sunlit_reduction_m==null?"直晒变化未知":`减少 ${metres(m.sunlit_reduction_m)}`;$("detour").textContent=m?`绕行变化 ${metres(m.detour_distance_m)}`:"比较未完成";
  const mock=m?.evidence==="mock"||b?.exposure_status==="mock"||c?.exposure_status==="mock";
  $("evidence").textContent=(mock?"人工暴露结果，仅供测试。":m?.evidence==="computed"?"使用计算暴露快照。":"暴露不完整；未知直晒显示为未提供，候选可能使用长度回退。")+" 接入位置来自源数据，尚未现场核验。";
  status(result.status==="ok"?`比较完成 · ${selections.origin.name} → ${selections.destination.name}`:messages[result.status]||"查询失败",result.status!=="ok");
  const points=[...(b?.geometry_3d||[]),...(c?.geometry_3d||[])];for(const p of Object.values(selections).filter(Boolean))points.push(p.point_3d);
  if(points.length)setView(bounds(points));else scheduleMap();
}
function queryTime(){const value=$("time").value;if(data.exposure&&value===initialTime)return data.exposure.timestamp;return value+(value.length===16?":00":"")+"+08:00";}
$("query").addEventListener("submit",async event=>{
  event.preventDefault();if(!data||!$("query").reportValidity())return;
  try{
    if(!await ensureSelection("origin")||!await ensureSelection("destination"))return;
    if(!selections.origin||!selections.destination||["origin","destination"].some(role=>$(role).value!==selections[role].name)){status("地点已更改，请重新选择后比较。",true);return;}
    invalidate();hideSuggestions("origin");hideSuggestions("destination");const version=generation;controller=new AbortController();$("submit").disabled=true;status("正在计算路线…");
    try{
      const body={network_version:data.network_version,origin_place:selections.origin.place_id,destination_place:selections.destination.place_id,timestamp:queryTime(),alpha:Number($("alpha").value),mode:$("mode").value,unknown_policy:"exclude"};
      for(const role of["origin","destination"])if($(role+"-entry").value)body[role+"_entry"]=$(role+"-entry").value;
      const response=await fetch("/api/compare",{method:"POST",headers:{"Content-Type":"application/json"},signal:controller.signal,body:JSON.stringify(body)});
      const result=await response.json();if(version!==generation)return;if(result.baseline)show(result);else status(result.message||messages[result.status]||"查询失败",true);
    }finally{if(version===generation)$("submit").disabled=false;}
  }catch(error){if(error.name!=="AbortError")status("无法连接本地路线服务，请检查服务是否仍在运行。",true);}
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
(async()=>{
  if(location.protocol==="file:"){$("file-help").hidden=false;$("badge").textContent="请通过启动入口打开";status("请双击项目根目录 start_map.cmd。",true);return;}
  try{
    const response=await fetch("/api/network");if(!response.ok)throw Error("network");data=await response.json();if(data.ui_version!=="named-places-v1")throw Error("restart old server");
    const buildings=document.createDocumentFragment();
    for(const b of data.buildings)for(const polygon of b.geometry_2d){const d=polygon.map(ring=>ring.map((p,i)=>`${i?"L":"M"}${p[0]},${-p[1]}`).join(" ")+" Z").join(" ");buildings.append(element("path",{d,class:"building-shape","fill-rule":"evenodd"}));}
    $("buildings").append(buildings);$("building-control").hidden=!data.buildings.length;
    $("building-info").textContent=`${data.buildings.length} 栋 · 简化轮廓`;syncBuildings();
    const lines=document.createDocumentFragment();
    for(const s of data.segments)lines.append(element("polyline",{points:s.geometry_3d.map(p=>`${p[0]},${-p[1]}`).join(" "),class:"network-line"}));
    $("network").append(lines);fullView=bounds(data.nodes.map(n=>n.point_3d));setView([...fullView]);
    const stamp=data.exposure?.timestamp||new Date().toISOString();$("time").value=new Date(new Date(stamp).getTime()+8*3600000).toISOString().slice(0,19);initialTime=$("time").value;
    const mock=data.exposure?.coverage.statuses.mock>0;$("badge").textContent=data.artificial_geometry?"人工路网 · 人工暴露":mock?"本地路网 · 人工暴露":data.exposure?"本地路网 · 计算暴露":"本地路网 · 暴露未接入";
    $("versions").textContent=`网络 ${data.network_version}；暴露 ${data.exposure?.exposure_version||"未接入"}。`;$("submit").disabled=false;status("输入起点和终点地名，例如 IFC → 香港站。");
    if(data.shade_map){
      try{
        const response=await fetch("/api/shade");if(!response.ok)throw Error("shade");const shade=await response.json();
        if(shade.network_version!==data.network_version||shade.exposure_version!==data.exposure.exposure_version||shade.timestamp!==data.exposure.timestamp)throw Error("shade version");
        drawShade(shade);
      }catch{status("路网和路线比较可用，但道路遮荫图层加载失败。",true);}
    }
    // Named query links reopen a reproducible preview without exposing node IDs.
    const preset=new URLSearchParams(location.search),from=preset.get("from"),to=preset.get("to");
    if(from&&to&&from.length<=100&&to.length<=100){
      $("origin").value=from;$("destination").value=to;
      const weight=preset.get("alpha");
      if(weight!==null&&weight.trim()!==""&&Number.isFinite(Number(weight))&&Number(weight)>=0)$("alpha").value=String(Number(weight));
      $("query").requestSubmit();
    }
  }catch{data=null;$("badge").textContent="加载失败";status("地图加载失败。请停止旧服务，再双击 start_map.cmd 重新启动。",true);}
})();
