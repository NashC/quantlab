"use strict";
globalThis.signalWeightedPlan=function(panel,menu,settings,share,window){
 if(!Number.isFinite(share)||share<0||share>1||!Number.isInteger(window)||window<2||window>252)
  throw Error("Use a 0–100% inverse volatility share and 2–252 prior sessions.");
 const plan=signalTargets(panel,menu,settings);
 if(!share){
  for(const d of plan.decisions)for(const r of d.selected)r.weight=plan.targets[d.fill][1][r.code];
  return plan;
 }
 for(const decision of plan.decisions){
  const date=decision.fill,entry=plan.targets[date];
  const i=panel.days.indexOf(date),original=entry[1],raw=[];
  for(const code of Object.keys(original)){
   const sigma=signalVolatility(panel.columns[code],i,window);
   if(!(Number.isFinite(sigma)&&sigma>1e-12))throw Error("Unavailable risk estimate for "+code+" at "+date);
   raw.push([code,1/sigma]);
  }
  const sum=raw.reduce((a,[,x])=>a+x,0);
  entry[1]=Object.fromEntries(raw.map(([k,x])=>[k,(1-share)*original[k]+share*x/sum]));
  for(const selected of decision.selected)selected.weight=entry[1][selected.code];
 }
 return plan;
};
