"use strict";
globalThis.signalEraPairs=function(pack,run){
 // Use the same independent 105-month interval in each sector panel.
 return ["earlier","sectors"].map(key=>{
  const menu=pack.menus[key],panel=pack.panels[menu.period];
  const first=key==="earlier"?"2002-04":"2012-04",last=key==="earlier"?"2010-12":"2020-12";
  const months=Object.keys(menu.counts).sort().filter(d=>d.slice(0,7)>=first&&d.slice(0,7)<=last);
  const end=panel.days.findLast(d=>d.startsWith(last));
  const expected="XLB XLE XLF XLI XLK XLP XLU XLV XLY";
  if(months.length!==105||!end||months.some(d=>Object.keys(menu.targets.equal[d][1]).sort().join(" ")!==expected))
   return {key,reason:"Missing common sector membership or dates."};
  const settings={...run.settings,start:months[0],end,count:3,buffer:0};
  const rows=signalPaired(panel,menu,{...run,settings}).filter(r=>r.settings.lookback===settings.lookback);
  return {key,start:settings.start,end,rows};
 });
};
