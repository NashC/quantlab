"use strict";
globalThis.signalFundDrift=function(sessions){
 const peaks=new Map();
 for(const s of sessions){
  for(const h of s.holdings){
   if(!Number.isFinite(h.weight)||!Number.isFinite(h.target))throw Error("Missing holding weight.");
   const drift=s.day===s.lastFill?0:h.weight-h.target;
   if(!peaks.has(h.code)||Math.abs(drift)>Math.abs(peaks.get(h.code).drift))
    peaks.set(h.code,{...h,drift,day:s.day,lastFill:s.lastFill});
  }
 }
 return [...peaks.values()].sort((a,b)=>Math.abs(b.drift)-Math.abs(a.drift));
};
