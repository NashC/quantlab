"use strict";
globalThis.signalEraPairs=function(pack,run){
 // Use the same independent 105-month interval in each sector panel.
 return ["earlier","sectors"].map(key=>{
  const menu=pack.menus[key],panel=pack.panels[menu?.period];
  const first=key==="earlier"?"2002-04":"2012-04",last=key==="earlier"?"2010-12":"2020-12";
  if(!panel||!menu.targets?.equal)return {key,reason:'Missing sector panel.'};
  const months=Object.keys(menu.counts).sort().filter(d=>d.slice(0,7)>=first&&d.slice(0,7)<=last);
  const end=panel.days.findLast(d=>d.startsWith(last));
  const expected="XLB XLE XLF XLI XLK XLP XLU XLV XLY";
  if(months.length!==105||!end||months.some((d,i)=>{
   const j=panel.days.indexOf(d),entry=menu.targets.equal[d],members=entry?.[1];
   const month=Number(d.slice(0,4))*12+Number(d.slice(5,7));
   return month!==Number(first.slice(0,4))*12+4+i||j<1||!members||entry[0]!==panel.days[j-1]||
    Object.keys(members).sort().join(" ")!==expected||Object.values(members).some(w=>Math.abs(w-1/9)>1e-10||!Number.isFinite(w));
  }))
   return {key,reason:"Missing common sector membership or dates."};
  const settings={...run.settings,start:months[0],end,count:3,buffer:0};
  const rows=signalPaired(panel,menu,{...run,settings},[settings.lookback]);
  return {key,start:settings.start,end,rows};
 });
};
