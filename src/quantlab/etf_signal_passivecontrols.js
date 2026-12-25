"use strict";
// Passive mixes rebalance on the original strategy's dates.
globalThis.signalPassive=function(panel,menu,plan,mixes=[["80/20 SPY/BIL",{SPY:.8,BIL:.2}],["60/40 SPY/AGG",{SPY:.6,AGG:.4}]]){
 return mixes.map(([name,weights])=>{
  const orders={};
  const values=Object.values(weights);
  if(values.some(w=>!Number.isFinite(w)||w<=0)||Math.abs(values.reduce((a,b)=>a+b,0)-1)>1e-10)
   return {name,reason:"Positive portfolio weights must total 100%."};
  for(const code of Object.keys(weights)){
   const series=panel.columns[code];
   if(!series)return {name,reason:"No "+code+" history"};
   for(let i=plan.from;i<=plan.to;i++)
    if(!Number.isFinite(series[i])||series[i]<=-1)return {name,reason:code+" incomplete on "+panel.days[i]};
  }
  for(const [fill,[signal]] of Object.entries(plan.targets)){
   const [date,members]=menu.targets.equal[fill]||[];
   if(!members||date!==signal)return {name,reason:"Unmatched signal on "+fill};
   const missing=Object.keys(weights).find(k=>!(members[k]>0));
   if(missing)return {name,reason:missing+" outside universe on "+fill};
   orders[fill]=[signal,weights];
  }
  return {name,orders};
 });
};
