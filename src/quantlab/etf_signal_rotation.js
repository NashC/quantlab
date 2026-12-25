"use strict";
globalThis.signalGuideRotation=function(plan){
 let prior=new Set();
 return plan.decisions.map(d=>{
  const current=new Set(d.selected.map(s=>s.code));
  const exits=[...prior].filter(k=>!current.has(k));
  const entries=[...current].filter(k=>!prior.has(k));
  prior=current;
  return {date:d.fill,signal:d.signal,entries,exits,
   ranks:d.selected.map(s=>s.rank+". "+s.code),weight:1/current.size};
 });
};
