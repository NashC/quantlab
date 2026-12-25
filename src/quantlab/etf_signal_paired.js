"use strict";
// Compare both rules on identical dates and positions, retaining blocked variants.
globalThis.signalPaired=function(panel,menu,run,windows=[63,126,252,run.settings.lookback]){
 const {settings:s,valuation,bp}=run;
 const looks=[...new Set(windows)].sort((a,b)=>a-b);
 return looks.flatMap(lookback=>["momentum","volatility"].map(rule=>{
  const settings={...s,lookback,rule,skip:rule==="momentum"?s.skip:0};
  try{
   const plan=signalTargets(panel,menu,settings);
   const [signal,equal,spy]=compareSignals(panel,plan,valuation,bp);
   const summary=({path,...metrics})=>metrics;
   return {settings,net:summary(signal),equal:summary(equal),spy:summary(spy)};
  }catch(e){return {settings,net:{reason:e.message}};}
 }));
};
