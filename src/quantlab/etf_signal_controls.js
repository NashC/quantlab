"use strict";
// Build the same scheduled fills for each rule without touching the original orders.
globalThis.signalControlOrders=function(panel,plan,fold){
 const spy={},combined={};
 const screened=fold.variants.find(x=>x.name==="Correlation");
 let reason=screened?.reason||(!screened?"Missing correlation screen":null);
 for(const [fill,[signal]] of Object.entries(plan.targets)){
  spy[fill]=[signal,{SPY:1}];
  if(!reason){
   try{
    combined[fill]=[signal,signalInverseWeights(panel,panel.days.indexOf(fill),screened.orders[fill][1])];
   }catch(e){reason=e.message;}
  }
 }
 return [{name:"SPY target",orders:spy},{name:"Selected",orders:plan.targets},
  {name:"Combined",orders:reason?null:combined,reason}];
};
globalThis.signalExposureSpy=function(orders,reserve="Idle"){
 return Object.fromEntries(Object.entries(orders).map(([fill,[signal,w]])=>{
  const invested=Object.entries(w).reduce((sum,[code,v])=>sum+(code===reserve?0:v),0);
  return [fill,[signal,invested>0?{SPY:Math.min(1,invested)}:{}]];
 }));
};
