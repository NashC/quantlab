"use strict";
globalThis.signalSizeCadence=function(panel,menu,search){
 const frequency=search.winner.frequency==="monthly"?"quarterly":"monthly";
 try{
  const alternate=signalFamilyPlan(panel,menu,{...search.winner,frequency,start:search.test,end:search.end});
  const sample=signalValidateFundPlan(panel,alternate);
  if(sample.days.length!==search.days.length||sample.days.some((d,i)=>d!==search.days[i]))
   throw Error("Unmatched evaluation sessions.");
  return {frequency,sample,alternate};
 }catch(e){return {frequency,reason:e.message};}
};
globalThis.signalSizePair=function(sample,targets,equal,share,bp){
 const run=source=>replayTargets(sample,signalFundOrders(source,sample.days[0],share),"strict",bp);
 const a=run(targets),b=run(equal);
 return {nav:a.nav,equal:b.nav,drawdown:a.drawdown,equalDrawdown:b.drawdown,
  first:sample.days[0],fills:share?Object.keys(targets).length:1,
  reason:[a.reason&&"Selected · "+a.reason,b.reason&&"Equal · "+b.reason].filter(Boolean).join(" · ")||undefined};
};
