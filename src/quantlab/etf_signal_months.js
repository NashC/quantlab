"use strict";
// Sum changes in the dollar gap. Both portfolios start at one, including entry fees.
globalThis.signalMonths=function(days,a,b){
 if(!a?.path||!b?.path)return null;
 const changes=new Map();
 let prior=0;
 for(let i=0;i<days.length;i++){
  const month=days[i].slice(0,7),gap=a.path[i]-b.path[i];
  changes.set(month,(changes.get(month)||0)+gap-prior);prior=gap;
 }
 const months=Array.from(changes,([month,gap])=>({month,gap}));
 return {months,worst:months.reduce((x,y)=>x.gap<=y.gap?x:y),negative:months.filter(x=>x.gap< -1e-12).length};
};
