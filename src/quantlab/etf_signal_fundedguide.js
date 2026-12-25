"use strict";
globalThis.signalFundedGuide=function(panel,plan,bp){
 for(const [date,[signal,target]] of Object.entries(plan.targets)){
  const weights=Object.values(target);
  if(signal>=date||weights.some(w=>!Number.isFinite(w)||w<=0)||
     Math.abs(weights.reduce((a,b)=>a+b,0)-1)>1e-10)throw Error("Invalid funded target on "+date);
 }
 const sample={days:panel.days.slice(plan.from,plan.to+1),columns:panel.columns,offset:plan.from};
 return [0,.1,.2,.4,1].map(share=>{
  const orders=signalFundOrders(plan.targets,sample.days[0],share);
  const path=[],net=replayTargets(sample,orders,"strict",bp,path);
  if(net.reason)return {share,net};
  return {share,net,exposure:signalFundExposure(orders),
   recovery:signalFundRecovery(panel,plan,path,net),
   costs:signalFundCosts(sample,orders,bp,net),years:signalFundYears(sample.days,path)};
 });
};
