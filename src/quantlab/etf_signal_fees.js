"use strict";
globalThis.signalFeeSweep=function(panel,menu,run){
 const {settings,valuation,bp}=run;
 const plan=signalTargets(panel,menu,settings);
 const levels=[...new Set([0,bp,Math.min(100,bp+10),Math.min(100,bp+25)])].sort((a,b)=>a-b);
 return levels.map(cost=>{
  const [signal,equal,spy]=compareSignals(panel,plan,valuation,cost);
  const edge=benchmark=>Number.isFinite(signal.cagr)&&Number.isFinite(benchmark.cagr)?signal.cagr-benchmark.cagr:null;
  return {cost,reason:signal.reason,cagr:signal.cagr,fees:signal.fees,drawdown:signal.drawdown,
   equal:edge(equal),spy:edge(spy),equalReason:equal.reason,spyReason:spy.reason};
 });
};
