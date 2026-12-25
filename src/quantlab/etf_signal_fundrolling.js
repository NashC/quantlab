"use strict";
globalThis.signalRollingEdges=function(days,path,benchmark,horizon){
 if(days.some((d,i)=>typeof d!=='string'||(i&&days[i-1]>=d))||!Number.isInteger(horizon)||horizon<1||path.length!==days.length||benchmark.length!==days.length||
    ![path,benchmark].every(a=>a.every(v=>Number.isFinite(v)&&v>0)))throw Error("Invalid rolling comparison.");
 if(horizon>=days.length)return null;
 let wins=0,count=0,total=0,worst=Infinity,start,end,selectedReturn,benchmarkReturn;
 for(let i=horizon;i<days.length;i++){
  const edge=path[i]/path[i-horizon]-benchmark[i]/benchmark[i-horizon];
  if(edge>1e-12)wins++;
  total+=edge;count++;
  if(!Number.isFinite(edge))throw Error('Invalid rolling return.');
  if(edge<worst){selectedReturn=path[i]/path[i-horizon]-1;benchmarkReturn=benchmark[i]/benchmark[i-horizon]-1;worst=edge;start=days[i-horizon];end=days[i];}
 }
 return {count,winRate:wins/count,mean:total/count,worst,start,end,selectedReturn,benchmarkReturn};
};
globalThis.signalFundRolling=function(panel,plan,share,bp){
 const days=panel.days.slice(plan.from,plan.to+1),paths=[];
 const accounts=signalFundControl(panel,plan,share,bp,paths);
 const rows=[];
 for(const i of [1,2]){
  const reason=accounts[0].reason||accounts[i].reason;
  for(const n of [63,126,252]){
   rows.push({name:accounts[i].model,n,reason,stats:reason?null:signalRollingEdges(days,paths[0],paths[i],n)});
  }
 }
 return rows;
};
