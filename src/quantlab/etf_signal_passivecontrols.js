"use strict";
// Passive mixes rebalance on the original strategy's dates.
globalThis.signalPassive=function(panel,menu,plan){
 return [["80/20 SPY/BIL",{SPY:.8,BIL:.2}],["60/40 SPY/AGG",{SPY:.6,AGG:.4}]].map(([name,weights])=>{
  const orders={};
  for(const code of Object.keys(weights)){
   const series=panel.columns[code];
   if(!series)return {name,reason:"No "+code+" history"};
   for(let i=plan.from;i<=plan.to;i++)
    if(!Number.isFinite(series[i])||series[i]<=-1)return {name,reason:code+" incomplete on "+panel.days[i]};
  }
  for(const [fill,[signal]] of Object.entries(plan.targets)){
   const [date,members]=menu.targets.equal[fill];
   if(date!==signal||Object.keys(weights).some(k=>!(members[k]>0)))return {name,reason:"Outside universe on "+fill};
   orders[fill]=[signal,weights];
  }
  return {name,orders};
 });
};
