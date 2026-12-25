"use strict";
// Apply both controls to the same risky target. No leverage or cash yield.
globalThis.signalGuard=function(panel,carry,run,limit,cap){
 try{
  if(!(limit>0&&limit<=1&&cap>0&&cap<=1))throw Error("Invalid portfolio limits.");
  const {from,to,targets}=carry.plan,orders={};
  let totalCash=0,peak=0,scaled=0;
  for(const [day,[signal,w]] of Object.entries(targets)){
   const i=panel.days.indexOf(day);
   if(signal!==panel.days[i-1])throw Error("Risk data timing mismatch.");
   const clipped=Object.entries(w).map(([k,v])=>[k,Math.min(cap,v)]);
   const invested=clipped.reduce((a,[,v])=>a+v,0);
   const normalized=Object.fromEntries(clipped.map(([k,v])=>[k,v/invested]));
   const {vol}=signalVolTarget(panel,i,normalized,limit);
   const scale=Math.min(1,limit/(vol*invested));
   const allocation=Object.fromEntries(clipped.map(([k,v])=>[k,v*scale]));
   orders[day]=[signal,allocation];
   peak=Math.max(peak,...Object.values(allocation));
   totalCash+=Math.max(0,1-invested*scale);
   if(invested*scale<1-1e-12)scaled++;
  }
  const sample={days:panel.days.slice(from,to+1),columns:panel.columns,offset:from};
  const net=replayTargets(sample,orders,run.valuation,run.bp,[],true);
  if(net.reason)throw Error(net.reason);
  const fills=Object.keys(orders).length;
  return {net,peak,scaled,fills,meanCash:totalCash/fills};
 }catch(e){return {reason:e.message};}
};
