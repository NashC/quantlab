"use strict";
globalThis.signalFundHold=function(panel,plan,share,bp){
 const sample=signalValidateFundPlan(panel,plan);
 const first=sample.days[0];
 const orders=signalFundOrders({[first]:plan.equal[first]},first,share);
 const net=replayTargets(sample,orders,"strict",bp);
 return {model:"Buy and hold",...net};
};
