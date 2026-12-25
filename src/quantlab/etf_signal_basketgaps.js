"use strict";
globalThis.signalBasketGaps=function(panel,menu){
 const dates=Object.keys(menu.targets.equal).sort();
 return menu.requested.map(code=>{
  const active=dates.filter(d=>menu.targets.equal[d][1][code]>0);
  const gaps=dates.filter(d=>d>active[0]&&d<active.at(-1)&&!menu.targets.equal[d][1][code]);
  const column=panel.columns[code],missing=panel.days.filter((_,i)=>!Number.isFinite(column[i])||column[i]<=-1);
  return {code,count:active.length,first:active[0],last:active.at(-1),gaps,missing:missing.length,firstMissing:missing[0]};
 });
};
