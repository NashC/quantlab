"use strict";
// Each window starts independently. No concatenation or changes to universe screens.
globalThis.signalBlendHistory=async function(pack,run,share,pause){
 const rows=[];
 for(const [key,menu] of Object.entries(pack.menus)){
  const panel=pack.panels[menu.period],days=panel.days;
  const first=Number(days[0].slice(0,4)),last=Math.min(2020,Number(days.at(-1).slice(0,4)));
  for(let year=first;year<=last-2;year++){
   await pause();
   const start=days.find(d=>d.startsWith(year+"-01")),end=days.findLast(d=>d.startsWith((year+2)+"-12"));
   const row={key,year,start,end};rows.push(row);
   try{
    if(!start||!end)throw Error("Incomplete window.");
    const months=days.filter((d,i)=>d>=start&&d<=end&&(!i||days[i-1].slice(0,7)!==d.slice(0,7)));
    if(months.length!==36||months.some(d=>!menu.counts[d]||!menu.targets.equal[d]))throw Error("Incomplete monthly history.");
    if(days.indexOf(start)<run.settings.lookback)throw Error("Insufficient prior sessions for the initial lookback.");
    if(months.some(d=>menu.targets.equal[d][0]!==days[days.indexOf(d)-1]))throw Error("Unmatched prior close.");
    const plans=signalSleeves(panel,menu,{...run.settings,start,end});
    const plan=signalBlendPlan(plans,share);
    const fills=months.filter(d=>run.settings.frequency==="monthly"||Number(d.slice(5,7))%3===1);
    if(fills.length!==Object.keys(plan.targets).length||fills.some(d=>!plan.targets[d]))throw Error("Missing rebalance.");
    const net=replayTargets({days:days.slice(plan.from,plan.to+1),columns:panel.columns,offset:plan.from},plan.targets,"strict",run.bp);
    if(net.reason)throw Error(net.reason);
    row.net=net;
   }catch(e){row.reason=e.message;}
  }
 }
 return rows;
};
