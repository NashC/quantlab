"use strict";
globalThis.signalShocks=function(orders){
 const weights=Object.values(orders).at(-1)[1],codes=["SPY","AGG","GLD","EFA"];
 if(Object.entries(weights).some(([k,v])=>!codes.includes(k)||!Number.isFinite(v)||v<0)||
    Math.abs(Object.values(weights).reduce((a,b)=>a+b,0)-1)>1e-10)throw Error("Incomplete shock exposures.");
 const cases=[["Equity crash",[-.35,.05,.05,-.35]],["Stock and bond decline",[-.2,-.15,0,-.2]],["Inflation shock",[-.15,-.12,.15,-.15]]];
 return cases.map(([name,shock])=>{
  const loss=codes.reduce((a,k,i)=>a+(weights[k]||0)*shock[i],0);
  return {name,shock,change:loss,base:.6*shock[0]+.4*shock[1]};
 });
};
globalThis.signalSensitivity=function(panel,menu,run,cap,blend){
 const {days,bp,valuation}=run,sample={days,columns:panel.columns,offset:panel.days.indexOf(days[0])};
 const caps=[...new Set([.25,cap,.6])].sort((a,b)=>a-b);
 return caps.map(limit=>{
  try{
   const {orders}=signalFunded(panel,menu,run,limit,blend);
   return {limit,net:replayTargets(sample,orders,valuation,bp,[])};
  }catch(e){return {limit,net:{reason:e.message}};}
 });
};
