"use strict";
globalThis.signalGrid=function(base,looks,sizes){
 function axis(input,min,max){
  const parts=input.split(",").map(v=>v.trim());
  if(parts.some(v=>!/^\d+$/.test(v)||+v<min||+v>max))
   throw Error("Enter comma-separated whole numbers from "+min+" to "+max+".");
  return [...new Set(parts.map(Number))].sort((a,b)=>a-b);
 }
 const l=axis(looks,2,252),n=axis(sizes,1,100);
 if(l.length*n.length>12||l.length*n.length<2)throw Error("Choose 2 to 12 unique combinations.");
 return l.flatMap(lookback=>n.map(count=>({...base,lookback,count})));
};
globalThis.signalTrial=function(panel,menu,s,valuation,bp,stress=false){
 try{
  const plan=signalTargets(panel,menu,s);
  const sample={days:panel.days.slice(plan.from,plan.to+1),columns:panel.columns,offset:plan.from};
  const net=replayTargets(sample,plan.targets,valuation,bp);
  const high=stress&&!net.reason?replayTargets(sample,plan.targets,valuation,Math.min(100,bp+10)):null;
  return {s,net,high};
 }catch(e){return {s,net:{reason:e.message}};}
};
