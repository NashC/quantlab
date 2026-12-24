"use strict";
// Sum changes in the dollar gap. Both portfolios start at one, including entry fees.
globalThis.signalMonths=function(days,a,b){
 if(!days.length||days.length!==a?.path?.length||days.length!==b?.path?.length||
    !a.path.every(Number.isFinite)||!b.path.every(Number.isFinite))return null;
 const changes=new Map();
 let prior=0;
 for(let i=0;i<days.length;i++){
  const month=days[i].slice(0,7),gap=a.path[i]-b.path[i];
  const row=changes.get(month)||{month,opening:prior};
  row.closing=gap;row.gap=gap-row.opening;
  changes.set(month,row);prior=gap;
 }
 const months=Array.from(changes.values());
 return {months,worst:months.reduce((x,y)=>x.gap<=y.gap?x:y),negative:months.filter(x=>x.gap< -1e-12).length};
};
