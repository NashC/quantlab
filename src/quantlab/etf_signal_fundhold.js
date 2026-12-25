"use strict";
globalThis.signalFundHold=function(panel,plan,share,bp){
 const sample=signalValidateFundPlan(panel,plan);
 const first=sample.days[0];
 const orders=signalFundOrders({[first]:plan.equal[first]},first,share);
 for(const code of Object.keys(orders[first][1])){
  const col=sample.columns[code];
  const gap=sample.days.findIndex((_,i)=>!Number.isFinite(col?.[sample.offset+i])||col[sample.offset+i]<=-1);
  if(gap>=0)return {model:"Buy and hold",reason:code+" "+sample.days[gap]+" missing or invalid return"};
 }
 const net=replayTargets(sample,orders,"strict",bp);
 return {model:"Buy and hold",...net};
};
