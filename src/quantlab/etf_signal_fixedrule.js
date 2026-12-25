"use strict";
globalThis.signalGuideGrid=function(frequency,looks,sizes,fixed){
 const base={rule:"momentum",frequency,buffer:0,skip:0};
 if(!fixed)return signalGrid(base,looks,sizes);
 if(!["momentum","volatility","downside","reversal"].includes(fixed)||
    ![looks,sizes].every(v=>typeof v==="string"&&/^\d+$/.test(v.trim()))||
    +looks<2||+looks>252||+sizes<1||+sizes>100)
  throw Error("Fixed rules need one lookback (2–252) and one position count (1–100).");
 return [{...base,rule:fixed,lookback:+looks,count:+sizes}];
};
globalThis.signalFixedConfig=function(config){
 const {key,frequency,looks,sizes,bp,fixed}=config;
 const base={key,frequency,looks,sizes,bp};
 if(fixed!==undefined){
  if(!fixed)throw Error("Invalid fixed rule.");
  signalGuideGrid(frequency,looks,sizes,fixed);
  base.fixed=fixed;
 }
 return base;
};
