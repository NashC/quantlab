"use strict";
globalThis.inspectCoverage=function(menu,fill,put,pct){
 const dates=Object.keys(menu.counts).sort();
 let previous;
 for(const day of dates){
  const [screen,used]=menu.counts[day];
  const names=new Set(Object.keys(menu.targets.equal[day][1]));
  const shared=previous?[...names].filter(x=>previous.has(x)).length:0;
  put(day,screen,used,screen-used,pct(used/screen),previous?used-shared:"—",previous?previous.size-shared:"—");
  previous=names;
 }
 const counts=dates.map(day=>menu.counts[day][1]);
 return fill+" · "+menu.counts[fill][1]+" used of "+menu.counts[fill][0]+" screened · Monthly range "+Math.min(...counts)+"–"+Math.max(...counts)+". Universe rules and liquidity caps can reduce counts.";
};
globalThis.inspectForecast=function(menu,fill,put,pct,label){
 const reserve=menu.targets.risk_spy&&Object.values(menu.targets.risk_spy).some(([,w])=>Object.hasOwn(w,"CASH0"))?"CASH0":"BIL";
 for(const [arm,[target,fraction]] of Object.entries(menu.risk[fill])){
  put(label(arm),arm.startsWith("mix_")?"Combined pair":"Three-way",pct(target),pct(fraction),pct(1-fraction),pct(menu.targets[arm][fill][1][reserve]||0));
 }
 return "Signal "+menu.targets.risk_spy[fill][0]+" · Scheduled fill "+fill+". Total reserve holdings include any reserve ETF inside the risky basket. The pair and three-way groups have separate volatility targets. Realized risk can differ. Reserve is "+(reserve==="CASH0"?"zero-return cash":"BIL")+".";
};
