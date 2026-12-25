"use strict";
// Evaluate each complete calendar year separately. Never use the outcome to filter a universe.
globalThis.signalQualifyYears=async function(pack,run,pause){
 const result=[];
 for(const [key,menu] of Object.entries(pack.menus)){
  const panel=pack.panels[menu.period],days=panel.days;
  for(const year of new Set(days.map(d=>d.slice(0,4)))){
   await pause();
   const start=days.find(d=>d.startsWith(year+"-01")),end=days.findLast(d=>d.startsWith(year+"-12"));
   const row={key,year,start,end};result.push(row);
   try{
    if(!start||!end||end>"2020-12-31")throw Error("Incomplete discovery year");
    const months=days.filter((d,i)=>d.startsWith(year)&&(!i||d.slice(0,7)!==days[i-1].slice(0,7)));
    if(months.length!==12||months.some(d=>!menu.counts[d]||!menu.targets.equal[d]))throw Error("Missing monthly calendar");
    const plan=signalTargets(panel,menu,{...run.settings,start,end});
    const schedule=months.filter(d=>run.settings.frequency==="monthly"||Number(d.slice(5,7))%3===1);
    if(plan.decisions.length!==schedule.length||schedule.some((d,i)=>plan.decisions[i].fill!==d))
     throw Error("Unexpected rebalance dates.");
    const sample={days:days.slice(plan.from,plan.to+1),columns:panel.columns,offset:plan.from};
    row.fills=plan.decisions.length;
    row.min=Math.min(...plan.decisions.map(d=>d.valid));
    row.selected=new Set(Object.values(plan.targets).flatMap(([,w])=>Object.keys(w))).size;
    const net=replayTargets(sample,plan.targets,"strict",run.bp);
    if(net.reason)throw Error(net.reason);
    row.strict=true;
   }catch(e){row.reason=e.message;}
  }
 }
 return result;
};
