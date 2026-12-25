"use strict";
globalThis.signalEpisodes=function(ctx,weights,path){
 if(!path?.length)return null;
 const {panel,from,to}=ctx,days=panel.days.slice(from,to+1);
 if(days.length!==path.length||!path.every(v=>Number.isFinite(v)&&v>0))throw Error("Misaligned stress path.");
 let peak=1,at=-1,high=-1,low=-1,depth=0,joint=0,worst=null,complete=true;
 for(let i=0;i<path.length;i++){
  const v=path[i];
  if(v>=peak){peak=v;at=i;}
  if(1-v/peak>depth){high=at;low=i;depth=1-v/peak;}
  if(i===0)continue;
  const equity=panel.columns.SPY?.[i+from],bond=panel.columns.AGG?.[i+from];
  if(!Number.isFinite(equity)||!Number.isFinite(bond)||equity<=-1||bond<=-1){complete=false;continue;}
  if(equity<0&&bond<0){
   joint++;
   const change=v/path[i-1]-1;
   if(!worst||change<worst.change)worst={day:days[i],change,equity,bond};
  }
 }
 const prior=high<0?1:path[high];
 const recovery=low<0?-1:path.findIndex((v,i)=>i>low&&v>=prior);
 return {depth,peak:low<0?null:high<0?"Entry capital":days[high],trough:days[low]??null,
  recovered:days[recovery]??null,elapsed:low<0?0:(recovery<0?days.length-1:recovery)-low,
  joint:complete?joint:null,worst:complete?worst:null,
  shock:-.30*((weights.SPY||0)+(weights.EFA||0))-.10*(weights.AGG||0)};
};
