"use strict";
// Sample every 21 sessions back from the latest close. No rebalancing at window starts.
globalThis.rollingConsistency=function({days,baseline,funded},growth,drawdown){
 if(!Number.isFinite(growth)||!Number.isFinite(drawdown))return null;
 if(days.length!==baseline.length||days.length!==funded.length||days.at(-1)>"2020-12-31")
  throw Error("Use matching discovery histories.");
 let passed=0,count=0,worst=Infinity;
 for(let end=days.length-1;end>=252;end-=21){
  const start=end-252;
  const years=(Date.parse(days[end])-Date.parse(days[start]))/31557600000;
  function stats(path){
   let peak=path[start],loss=0;
   for(let i=start+1;i<=end;i++){
    peak=Math.max(peak,path[i]);loss=Math.max(loss,1-path[i]/peak);
   }
   return {loss,factor:(path[end]/path[start])**(1/years)};
  }
  const a=stats(baseline),b=stats(funded);
  const change=(b.factor-a.factor)*100,improvement=(a.loss-b.loss)*100;
  if(change>=growth-1e-12&&improvement>=drawdown-1e-12)passed++;
  worst=Math.min(worst,change);count++;
 }
 return count?{passed,count,worst}:null;
};
