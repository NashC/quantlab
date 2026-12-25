"use strict";
globalThis.signalSearchCycles=function(panel,menu,r,bp){
 if(!r.winner)return [];
 const plan=signalFamilyPlan(panel,menu,r.winner);
 const train=compareSignals(panel,plan,"strict",bp);
 const samples=[["Training",panel.days.slice(plan.from,plan.to+1),train],["Evaluation",r.days,r.results]];
 return samples.flatMap(([period,days,results])=>{
  if(!results||results[0].reason||results[2].reason)return [];
  return signalRegimes(panel,{days,results}).map(row=>({period,...row}));
 });
};
