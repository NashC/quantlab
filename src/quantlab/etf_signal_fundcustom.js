"use strict";
globalThis.signalCustomShare=function(percent){
 if(!Number.isFinite(percent)||percent<0||percent>100)throw Error("Choose a strategy percentage between 0 and 100.");
 return percent/100;
};
globalThis.signalFundOrders=function(targets,first,share){
 if(!Number.isFinite(share)||share<0||share>1)throw Error("Invalid allocation.");
 const orders={};
 for(const [date,[signal,target]] of Object.entries(targets)){
  const values=Object.values(target);
  if(values.some(w=>!Number.isFinite(w)||w<=0)||Math.abs(values.reduce((a,b)=>a+b,0)-1)>1e-10)
   throw Error("Invalid source allocation.");
  if(!share&&date!==first)continue;
  const weights=share===1?{}:{SPY:1-share};
  if(share)for(const [code,w] of Object.entries(target)){
   weights[code]=(weights[code]||0)+share*w;
  }
  if(Math.abs(Object.values(weights).reduce((a,b)=>a+b,0)-1)>1e-10)throw Error("Unfunded allocation.");
  orders[date]=[signal,weights];
 }
 return orders;
};
