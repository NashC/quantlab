"use strict";
globalThis.signalStability=function(folds){
 const counts=new Map();
 let last=null,changes=0,adjacent=0,missing=0,single=0,blocked=0;
 for(const f of folds){
  if(!f.winner){missing++;last=null;continue;}
  if(!Number.isFinite(f.results?.[0]?.cagr))blocked++;
  if(f.valid===1)single++;
  const key=f.winner.lookback+" / "+f.winner.count;
  counts.set(key,(counts.get(key)||0)+1);
  if(last!==null){adjacent++;if(key!==last)changes++;}
  last=key;
 }
 return {counts:Object.fromEntries(counts),changes,adjacent,missing,single,blocked};
};
