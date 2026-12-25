"use strict";
globalThis.signalSchedule=function(ctx,weights,mode,band=.05){
 const {panel,menu,from,to,bp}=ctx;
 if(!["monthly","quarterly","annual","drift"].includes(mode))throw Error("Invalid schedule.");
 if(!(Number.isFinite(band)&&band>0&&band<=1))throw Error("Invalid drift band.");
 if(from<1||to<=from||to>=panel.days.length||panel.days[to]>"2020-12-31")throw Error("Invalid schedule dates.");
 const days=panel.days.slice(from,to+1),calendar={},codes=Object.keys(weights);
 for(const k of codes){
  const c=panel.columns[k];
  if(!c)return {reason:"Missing "+k};
  for(let i=from;i<=to;i++)if(!Number.isFinite(c[i])||c[i]<=-1)return {reason:"Incomplete "+k+" on "+panel.days[i]};
 }
 let holdings={...weights},month=0;
 for(let j=0;j<days.length;j++){
  const d=days[j],i=from+j;
  if(!j||days[j-1].slice(0,7)!==d.slice(0,7)){
   const total=Object.values(holdings).reduce((a,b)=>a+b,0);
   const drift=codes.some(k=>Math.abs(holdings[k]/total-weights[k])>=band-1e-12);
   const trade=!j||mode==="monthly"||mode==="quarterly"&&month%3===0||
    mode==="annual"&&month%12===0||mode==="drift"&&drift;
   if(trade){calendar[d]=[panel.days[i-1],{}];holdings={...weights};}
   month++;
   if(trade)continue;
  }
  // Evaluate month-end drift before the next fill. The replay marks old positions through fill close.
  if(mode==="drift")for(const k of codes)holdings[k]*=1+panel.columns[k][i];
 }
 const item=signalPassive(panel,menu,{from,to,targets:calendar},[[mode,weights]])[0];
 if(item.reason)return {reason:item.reason};
 const path=[];
 const net=replayTargets({days,offset:from,columns:panel.columns},item.orders,"strict",bp,path);
 return net.reason?{reason:net.reason}:{net,path,fills:Object.keys(calendar)};
};
