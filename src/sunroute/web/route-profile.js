"use strict";
(function(root){
  function runs(profile){
    const result=[];
    for(const p of profile.pieces){
      const previous=result[result.length-1];
      if(previous?.kind===p.kind){
        previous.length_m+=p.length_m;previous.to_m=p.to_m;
        const tail=previous.geometry_2d.at(-1),head=p.geometry_2d[0];
        if(Math.hypot(tail[0]-head[0],tail[1]-head[1])>1e-6)throw Error("Discontinuous exposure profile");
        previous.geometry_2d.push(...p.geometry_2d.slice(1));
      }else result.push({...p,geometry_2d:p.geometry_2d.map(x=>[...x])});
    }
    return result;
  }
  const api={runs};
  if(typeof module!=="undefined"&&module.exports)module.exports=api;
  else root.SunrouteProfile=api;
})(typeof globalThis!=="undefined"?globalThis:this);
