"use strict";
globalThis.signalFundExposure=function(orders){
 let max=null,low=1,high=0;
 for(const [date,[,weights]] of Object.entries(orders).sort(([a],[b])=>a.localeCompare(b))){
  const spy=weights.SPY||0;
  low=Math.min(low,spy);high=Math.max(high,spy);
  for(const [code,value] of Object.entries(weights))
   if(!max||value>max.value)max={date,code,value};
 }
 if(!max)throw Error("Expected at least one allocation.");
 const tied=Object.entries(orders[max.date][1]).filter(([,w])=>Math.abs(w-max.value)<1e-12).map(([code])=>code).sort();
 return {low,high,max,tied};
};
