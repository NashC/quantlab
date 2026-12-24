"use strict";
globalThis.menuStudies??={};
menuStudies.years={
 title:"Calendar-year comparison",
 headers:["Year","Model return","SPY","Equal weight","vs SPY","vs equal weight"],
 render({group,find,put,label,pct,loss,delta,model,fee}){
 const r=find(model),spy=find("SPY"),equal=find("equal");
 const stats=[spy,equal].map(ref=>({ref,wins:0,ties:0,n:0}));
 for(let y=+r.start.slice(0,4);y<=+r.end.slice(0,4);y++){
  const key="y"+y;
  put(y,pct(r[key]),pct(spy[key]),pct(equal[key]),delta(r[key],spy[key]),delta(r[key],equal[key]));
  for(const item of stats){
   if(r[key]===""||item.ref[key]==="")continue;
   item.n++;
   const difference=r[key]-item.ref[key];
   if(Math.abs(difference)<1e-12)item.ties++;
   else if(difference>0)item.wins++;
  }
 }
 if(r.reason)return label(model)+" blocked · "+r.reason+". Benchmark columns show only available results.";
 return label(model)+" · "+stats.map(({ref,wins,ties,n})=>ref.reason?label(ref.model)+" unavailable · "+ref.reason:
  wins+" of "+n+" years ahead of "+label(ref.model)+" ("+ties+" tied)").join(" · ")+". Annual differences are in percentage points.";
 }
};
