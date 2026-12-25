"use strict";
globalThis.signalFundBreadth=function(sessions){
 if(!sessions.length)throw Error("No holding dates.");
 let low=null,high=null,total=0;
 for(const {day,holdings} of sessions){
  let sum=0,squares=0;
  const seen=new Set();
  for(const {code,weight} of holdings){
   if(!code||seen.has(code))throw Error("Expected one combined weight per ETF.");
   seen.add(code);
   if(!Number.isFinite(weight)||weight<=0)throw Error("Invalid closing weight.");
   sum+=weight;squares+=weight*weight;
  }
  if(Math.abs(sum-1)>1e-9)throw Error("Closing weights do not sum to one.");
  const item={day,count:holdings.length,effective:1/squares};
  if(!low||item.effective<low.effective)low=item;
  if(!high||item.effective>high.effective)high=item;
  total+=item.effective;
 }
 return {low,high,average:total/sessions.length};
};
