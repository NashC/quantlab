"use strict";
globalThis.inspectCoverage=function(menu,fill,put,pct){
 const dates=Object.keys(menu.counts).sort();
 for(const day of dates){
  const [screen,used]=menu.counts[day];
  put(day,screen,used,screen-used,pct(used/screen));
 }
 const counts=dates.map(day=>menu.counts[day][1]);
 return fill+" · "+menu.counts[fill][1]+" used of "+menu.counts[fill][0]+" screened · Monthly range "+Math.min(...counts)+"–"+Math.max(...counts)+". Universe rules and liquidity caps can reduce counts.";
};
globalThis.inspectForecast=function(menu,fill,put,pct,label){
 for(const [arm,[target,fraction]] of Object.entries(menu.risk[fill])){
  put(label(arm),arm.startsWith("mix_")?"Combined pair":"Three-way",pct(target),pct(fraction),pct(1-fraction));
 }
 return "Forecasts use prior observations. The pair and three-way groups have separate volatility targets. Realized risk can differ. Reserve is "+(menu.targets.risk_spy&&Object.values(menu.targets.risk_spy).some(([,w])=>Object.hasOwn(w,"CASH0"))?"zero-return cash":"BIL")+".";
};
