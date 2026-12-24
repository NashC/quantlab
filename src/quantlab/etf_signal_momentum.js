"use strict";
// Use the preceding window, excluding the most recent skip sessions and the fill.
globalThis.signalMomentum=function(series,fill,lookback,skip){
 if(!Number.isInteger(skip)||skip<0||skip>=lookback||fill<lookback)
  throw Error("Skip must be smaller than the lookback.");
 let log=0;
 for(let i=fill-lookback;i<fill-skip;i++){
  const r=series[i];
  if(!Number.isFinite(r)||r<=-1)return null;
  log+=Math.log1p(r);
 }
 const score=Math.expm1(log);
 return Number.isFinite(score)?score:null;
};
