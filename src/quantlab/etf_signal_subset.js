"use strict";
// A user list can narrow each dated universe, never add a listing to it.
globalThis.signalSubset=function(menu,text){
 if(typeof text!=="string"||text.length>1200)throw Error("Use at most 1,200 characters.");
 if(!text.trim())return {menu,subset:""};
 const symbols=text.trim().toUpperCase().split(/[\s,]+/).sort();
 if(symbols.length>100||new Set(symbols).size!==symbols.length||symbols.some(k=>!k))
  throw Error("Enter 1–100 different tickers.");
 const missing=new Set(symbols),equal={};
 for(const [fill,[prior,members]] of Object.entries(menu.targets.equal)){
  const active=symbols.filter(k=>Object.hasOwn(members,k)&&members[k]>0);
  for(const k of active)missing.delete(k);
  equal[fill]=[prior,Object.fromEntries(active.map(k=>[k,1/active.length]))];
 }
 if(missing.size)throw Error("Outside the cached universe · "+[...missing].join(", "));
 return {menu:{...menu,requested:symbols,targets:{...menu.targets,equal}},subset:symbols.join(" ")};
};
