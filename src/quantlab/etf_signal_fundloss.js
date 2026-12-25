"use strict";
globalThis.signalFundLoss=function(sessions,episode){
 if(!episode.trough)return [];
 const values=new Map();
 for(let i=episode.high+1;i<=episode.low;i++){
  for(const [code,f] of sessions[i].flows){
   const v=values.get(code)||{code,gain:0,fee:0};
   v.gain+=f.gain;v.fee+=f.fee;values.set(code,v);
  }
 }
 const wealth=episode.high<0?1:sessions[episode.high].nav;
 const result=[...values.values()].map(v=>({...v,net:v.gain-v.fee,impact:(v.gain-v.fee)/wealth}));
 if(Math.abs(result.reduce((a,v)=>a+v.impact,0)+episode.depth)>1e-9)
  throw Error("Drawdown contributions do not reconcile.");
 return result.sort((a,b)=>a.impact-b.impact);
};
