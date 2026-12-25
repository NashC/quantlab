"use strict";
globalThis.signalFundExposure=function(orders){
 let max=null,low=1,high=0;
 for(const [date,[,weights]] of Object.entries(orders)){
  const spy=weights.SPY||0;
  low=Math.min(low,spy);high=Math.max(high,spy);
  for(const [code,value] of Object.entries(weights))
   if(!max||value>max.value)max={date,code,value};
 }
 return {low,high,max};
};
