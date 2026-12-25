"use strict";
globalThis.signalBasket=function(panel,menu,run,weights,path=[]){
 const parts=Object.entries(weights),from=panel.days.indexOf(run.days[0]);
 if(from<1||run.days.at(-1)>"2020-12-31"||run.days.some((d,j)=>panel.days[from+j]!==d)||
    !Object.hasOwn(run.targets,run.days[0]))throw Error("Invalid basket dates.");
 if(!parts.length||parts.some(([,x])=>!Number.isFinite(x)||x<=0)||Math.abs(parts.reduce((a,[,x])=>a+x,0)-1)>1e-10)
  throw Error("Positive weights must total 100%.");
 const risky=Object.fromEntries(parts.filter(([k])=>k!=="CASH"));
 const orders={};
 for(const [fill,[signal]] of Object.entries(run.targets)){
  const item=menu.targets.equal[fill];
  if(!run.days.includes(fill)||signal!==panel.days[panel.days.indexOf(fill)-1]||!item||item[0]!==signal)throw Error("Unmatched signal on "+fill);
  for(const k of Object.keys(risky))
   if(!Object.hasOwn(panel.columns,k)||!(item[1][k]>0))throw Error(k+" unavailable on "+fill+". No holdings dropped.");
  orders[fill]=[signal,risky];
 }
 return replayTargets({days:run.days,columns:panel.columns,offset:from},orders,run.valuation,run.bp,path,true);
};
globalThis.signalCustom=function(text){
 const weights={};
 for(const pair of text.trim().toUpperCase().split(/\s+/)){
  const match=/^([A-Z0-9.\-]{1,24})=(\d+(?:\.\d+)?)$/.exec(pair);
  if(!match||Object.hasOwn(weights,match[1]))throw Error("Use unique tickers, for example SPY=60 AGG=40.");
  weights[match[1]]=Number(match[2])/100;
 }
 return weights;
};
