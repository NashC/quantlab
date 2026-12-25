"use strict";
globalThis.signalWarmSearch=function(){
 const cache=new Map();
 return async function(panel,menu,config,pause,replay,source=panel){
  const key=JSON.stringify(config);
  if(!replay&&cache.has(key)&&cache.get(key).source===source){
   const entry=cache.get(key);
   cache.delete(key);cache.set(key,entry);
   return {r:entry.r,cycles:entry.cycles,warm:true};
  }
  const r=await signalSearch(panel,menu,config,pause);
  const cycles=signalSearchCycles(panel,menu,r,config.bp);
  const entry={r,cycles};
  if(!replay&&!r.reason){
   cache.set(key,{...entry,source});
   if(cache.size>3)cache.delete(cache.keys().next().value);
  }
  return {...entry,warm:false};
 };
};
