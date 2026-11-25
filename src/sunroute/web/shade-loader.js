"use strict";
(function(root){
  class ShadeLoader{
    constructor({fetchFrame,onStart,onReady,onError,validate=()=>{},limit=4}){
      if(!Number.isInteger(limit)||limit<1)throw Error("Invalid cache limit");
      Object.assign(this,{fetchFrame,onStart,onReady,onError,validate,limit});
      this.cache=new Map();this.generation=0;this.controller=null;
    }
    async load(timestamp){
      const generation=++this.generation;this.controller?.abort();this.controller=new AbortController();
      this.onStart();
      try{
        const key=new Date(timestamp).toISOString();
        let shade=this.cache.get(key);
        if(shade){this.cache.delete(key);this.cache.set(key,shade);}
        else{
          shade=await this.fetchFrame(timestamp,this.controller.signal);
          if(generation!==this.generation)return;
          if(new Date(shade.timestamp).toISOString()!==key)throw Error("Shade instant mismatch");
          this.validate(shade);
          this.cache.set(key,shade);
          while(this.cache.size>this.limit)this.cache.delete(this.cache.keys().next().value);
        }
        if(generation===this.generation)this.onReady(shade);
        return shade;
      }catch(error){if(generation===this.generation&&error.name!=="AbortError")this.onError(error);}
    }
  }
  if(typeof module!=="undefined"&&module.exports)module.exports=ShadeLoader;
  else root.SunrouteShadeLoader=ShadeLoader;
})(typeof globalThis!=="undefined"?globalThis:this);
