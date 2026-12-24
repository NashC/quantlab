"use strict";
globalThis.signalProductFilter=function(fill,evidence){
 const cache=new Map();
 return code=>{
  if(!cache.has(code)){
   const g=signalGearing(fill,{[code]:1},evidence);
   cache.set(code,g.conflicts.length?"conflict":g.flags.length?"excluded":g.unknown?"unknown":"allowed");
  }
  return cache.get(code);
 };
};
