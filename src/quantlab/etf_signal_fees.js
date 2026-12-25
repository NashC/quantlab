"use strict";
globalThis.signalFeeSweep=function(panel,menu,run){
 const {settings,valuation,bp}=run;
 const plan=signalTargets(panel,menu,settings);
 const levels=[...new Set([0,bp,Math.min(100,bp+10),Math.min(100,bp+25)])].sort((a,b)=>a-b);
 return levels.map(cost=>{
  const sample={days:panel.days.slice(plan.from,plan.to+1),columns:panel.columns,offset:plan.from};
  const spyOrder={[settings.start]:[plan.targets[settings.start][0],{SPY:1}]};
  const [signal,equal,spy]=[plan.targets,plan.equal,spyOrder].map(orders=>{
   try{return replayTargets(sample,orders,valuation,cost);}
   catch(e){return {reason:e.message};}
  });
  const edge=benchmark=>Number.isFinite(signal.cagr)&&Number.isFinite(benchmark.cagr)?signal.cagr-benchmark.cagr:null;
  return {cost,reason:signal.reason,cagr:signal.cagr,fees:signal.fees,drawdown:signal.drawdown,
   equal:edge(equal),spy:edge(spy),equalReason:equal.reason,spyReason:spy.reason};
 });
};
