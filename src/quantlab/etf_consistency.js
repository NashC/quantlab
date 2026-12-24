"use strict";
// Sample every 21 sessions back from the latest close. No rebalancing at window starts.
globalThis.rollingConsistency=function({days,baseline,funded},growth,drawdown,details){
 const scoring=Number.isFinite(growth)&&Number.isFinite(drawdown);
 if(days.length!==baseline.length||days.length!==funded.length||days.at(-1)>"2020-12-31"||
    ![baseline,funded].every(path=>path.every(v=>Number.isFinite(v)&&v>0)))
  throw Error("Use matching discovery histories.");
 let passed=0,count=0,worst=Infinity;
 for(let end=days.length-1;end>=252;end-=21){
  const start=end-252;
  const years=(Date.parse(days[end])-Date.parse(days[start]))/31557600000;
  if(!(years>0))throw Error("Invalid rolling window dates.");
  function stats(path){
   let peak=path[start],loss=0;
   for(let i=start+1;i<=end;i++){
    peak=Math.max(peak,path[i]);loss=Math.max(loss,1-path[i]/peak);
   }
   return {loss,factor:(path[end]/path[start])**(1/years)};
  }
  const a=stats(baseline),b=stats(funded);
  const change=(b.factor-a.factor)*100,improvement=(a.loss-b.loss)*100;
  const growthMiss=Number.isFinite(growth)&&change<growth-1e-12;
  const lossMiss=Number.isFinite(drawdown)&&improvement<drawdown-1e-12;
  if(scoring&&!growthMiss&&!lossMiss)passed++;
  if(details)details.push({start:days[start],end:days[end],change,improvement,growthMiss,lossMiss});
  worst=Math.min(worst,change);count++;
 }
 return count?{passed:scoring?passed:null,count,worst}:null;
};
