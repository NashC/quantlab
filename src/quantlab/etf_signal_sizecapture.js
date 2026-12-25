"use strict";
globalThis.signalSizeCapture=function(days,path,spy){
 if(!days.length||path.length!==days.length||spy.length!==days.length)throw Error("Unmatched capture sessions.");
 const up={n:0,portfolio:0,market:0},down={...up};
 let prior=1,priorSpy=1,flat=0,month;
 for(let i=0;i<days.length;i++){
  const date=days[i],serial=Number(date.slice(0,4))*12+Number(date.slice(5,7));
  if(!Number.isFinite(Date.parse(date))||new Date(date).toISOString().slice(0,10)!==date||
     date>"2020-12-31"||(i&&serial>month+1))throw Error("Invalid capture calendar.");
  month=serial;
  if(!Number.isFinite(path[i])||!Number.isFinite(spy[i])||path[i]<=0||spy[i]<=0||(i&&days[i]<=days[i-1]))
   throw Error("Invalid capture series.");
  if(i+1<days.length&&days[i+1].slice(0,7)===days[i].slice(0,7))continue;
  const x=path[i]/prior-1,y=spy[i]/priorSpy-1;
  prior=path[i];priorSpy=spy[i];
  if(Math.abs(y)<=1e-12){flat++;continue;}
  const group=y>0?up:down;
  group.n++;group.portfolio+=x;group.market+=y;
 }
 for(const g of [up,down])g.ratio=g.n?g.portfolio/g.market:null;
 return {up,down,flat};
};
