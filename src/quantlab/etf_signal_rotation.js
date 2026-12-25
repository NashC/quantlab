"use strict";
globalThis.signalGuideRotation=function(plan){
 let prior=new Set();
 return plan.decisions.map(d=>{
  const current=new Set(d.selected.map(s=>s.code));
  const [signal,weights]=plan.targets[d.fill];
  if(!current.size||current.size!==d.selected.length||Object.keys(weights).length!==current.size||
     signal!==d.signal||signal>=d.fill||d.selected.some((s,i)=>s.rank!==i+1||
      !Number.isFinite(weights[s.code])||Math.abs(weights[s.code]-1/current.size)>1e-12))
   throw Error("Selected ranks and targets differ on "+d.fill);
  const exits=[...prior].filter(k=>!current.has(k));
  const entries=[...current].filter(k=>!prior.has(k));
  prior=current;
  return {date:d.fill,signal:d.signal,entries,exits,
   ranks:d.selected.map(s=>s.rank+". "+s.code),weight:1/current.size};
 });
};
