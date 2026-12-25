"use strict";
globalThis.signalSizeDelay=function(panel,plan){
 const original=signalValidateFundPlan(panel,plan);
 const {days,columns,offset}=original;
 const targets={},equal={};
 for(const day of Object.keys(plan.targets)){
  const next=days[days.indexOf(day)+1];
  if(!next)return {reason:"Delayed fill outside the evaluation window on "+day};
  targets[next]=plan.targets[day];equal[next]=plan.equal[day];
 }
 // The first session earns zero while waiting. Only terminal wealth and drawdown are compared.
 return {sample:{days:days.slice(1),columns,offset:offset+1},targets,equal};
};
