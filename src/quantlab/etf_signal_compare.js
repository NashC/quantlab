"use strict";
globalThis.compareSignals=function(panel,plan,valuation,bp){
 const {from,to,targets,equal}=plan;
 const days=panel.days.slice(from,to+1);
 // Reference the immutable columns in place instead of copying every ETF for each run.
 const sample={days,columns:panel.columns,offset:from};
 const spy={[days[0]]:[targets[days[0]][0],{SPY:1}]};
 return [targets,equal,spy].map(orders=>{
  const path=[],net=replayTargets(sample,orders,valuation,bp,path);
  if(!net.reason)net.path=path;
  if(!net.reason)net.drag=bp?(net.cagr-replayTargets(sample,orders,valuation,0).cagr)*10000:0;
  return net;
 });
};
