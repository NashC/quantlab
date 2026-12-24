"use strict";
globalThis.compareSignals=function(panel,plan,valuation,bp){
 const {from,to,targets,equal}=plan;
 const days=panel.days.slice(from,to+1);
 const columns={};
 for(const [,weights] of Object.values(equal)){
  for(const code of Object.keys(weights)){
   if(!Object.hasOwn(columns,code))columns[code]=panel.columns[code].slice(from,to+1);
  }
 }
 columns.SPY=panel.columns.SPY.slice(from,to+1);
 const sample={days,columns};
 const spy={[days[0]]:[targets[days[0]][0],{SPY:1}]};
 return [targets,equal,spy].map(orders=>{
  const net=replayTargets(sample,orders,valuation,bp);
  if(!net.reason)net.drag=bp?(net.cagr-replayTargets(sample,orders,valuation,0).cagr)*10000:0;
  return net;
 });
};
