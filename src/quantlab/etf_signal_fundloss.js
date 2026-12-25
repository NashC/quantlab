"use strict";
globalThis.signalFundLoss=function(sessions,episode){
 if(!episode.trough)return [];
 if(!Number.isInteger(episode.high)||!Number.isInteger(episode.low)||episode.high< -1||
    episode.low<=episode.high||sessions[episode.low]?.day!==episode.trough||
    (episode.high<0?"Entry capital":sessions[episode.high]?.day)!==episode.peak)
  throw Error("Mismatched loss dates.");
 const values=new Map();
 for(let i=episode.high+1;i<=episode.low;i++){
  for(const [code,f] of sessions[i].flows){
   const v=values.get(code)||{code,gain:0,fee:0};
   v.gain+=f.gain;v.fee+=f.fee;values.set(code,v);
  }
 }
 const wealth=episode.high<0?1:sessions[episode.high].nav;
 const result=[...values.values()].map(v=>({...v,net:v.gain-v.fee,impact:(v.gain-v.fee)/wealth}));
 const actual=sessions[episode.low].nav/wealth-1;
 const attributed=result.reduce((a,v)=>a+v.impact,0);
 if(!Number.isFinite(actual)||!Number.isFinite(attributed)||Math.abs(actual-attributed)>1e-9||
    !Number.isFinite(episode.returns[0])||Math.abs(actual-episode.returns[0])>1e-9)
  throw Error("Drawdown contributions do not reconcile.");
 return result.sort((a,b)=>a.impact-b.impact);
};
