"use strict";
globalThis.signalAllocations=function(ctx){
 const rows=[],codes=["SPY","AGG","BIL","GLD","EFA"];
 function visit(i,left,w){
  if(i===codes.length-1){
   const weights=left?{...w,[codes[i]]:left/5}:w;
   const {net,reason}=signalSchedule(ctx,weights,ctx.frequency);
   rows.push({weights,net,reason});return;
  }
  for(let n=0;n<=left;n++)visit(i+1,left-n,n?{...w,[codes[i]]:n/5}:w);
 }
 visit(0,5,{});
 const valid=rows.filter(r=>r.net);
 for(const a of valid)a.frontier=!valid.some(b=>b.net.volatility<=a.net.volatility&&b.net.cagr>=a.net.cagr&&
  (b.net.volatility<a.net.volatility||b.net.cagr>a.net.cagr));
 return rows;
};
