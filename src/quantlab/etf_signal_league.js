"use strict";
globalThis.signalLeague=async function(panel,menu,run,share,window,pause){
 const rows=[];
 for(const rule of ["momentum","volatility"]){
  const settings={...run.settings,rule,skip:rule==="momentum"?run.settings.skip:0};
  for(const fraction of new Set([0,share,1])){
   await pause();
   rows.push(signalResilience(panel,menu,run,settings,fraction,window));
  }
 }
 rows.sort((a,b)=>Number.isFinite(b.floor)-Number.isFinite(a.floor)||(b.floor??0)-(a.floor??0));
 let rank=null,anchor=null;
 rows.forEach((row,i)=>{
  if(!Number.isFinite(row.floor))return;
  if(anchor===null||Math.abs(anchor-row.floor)>1e-12){rank=i+1;anchor=row.floor;}
  row.rank=rank;
 });
 return rows;
};
