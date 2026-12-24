"use strict";
globalThis.signalGrid=function(base,looks,sizes){
 function axis(input,min,max){
  const parts=input.split(",").map(v=>v.trim());
  if(parts.some(v=>!/^\d+$/.test(v)||+v<min||+v>max))
   throw Error("Enter comma-separated whole numbers from "+min+" to "+max+".");
  return [...new Set(parts.map(Number))].sort((a,b)=>a-b);
 }
 const l=axis(looks,2,252),n=axis(sizes,1,100);
 if(base.rule==="momentum"&&l[0]<=base.skip)throw Error("Each lookback must exceed the skipped sessions.");
 if(l.length*n.length>12||l.length*n.length<2)throw Error("Choose 2 to 12 unique combinations.");
 return l.flatMap(lookback=>n.map(count=>({...base,lookback,count})));
};
globalThis.signalTrial=function(panel,menu,s,valuation,bp,stress=false){
 try{
  const ties=[];
  const plan=signalTargets(panel,menu,s,stress?(fill,scored,weights)=>{
   for(const pair of signalTies(scored,weights))ties.push({fill,...pair});
  }:null);
  const sample={days:panel.days.slice(plan.from,plan.to+1),columns:panel.columns,offset:plan.from};
  const net=replayTargets(sample,plan.targets,valuation,bp);
  let high=null;
  if(stress&&!net.reason&&bp<100){
   try{high=replayTargets(sample,plan.targets,valuation,Math.min(100,bp+10));}
   catch(e){high={reason:e.message};}
  }
  return {s,net,high,ties};
 }catch(e){return {s,net:{reason:e.message}};}
};
