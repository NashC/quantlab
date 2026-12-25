"use strict";
// Repeat the active rule on each complete parent universe. Never pool their returns.
globalThis.signalReach=async function(pack,run,pause){
 const rows=[],s=run.settings;
 for(const [key,menu] of Object.entries(pack.menus)){
  await pause();
  const panel=pack.panels[menu.period];
  if(!panel.days.includes(s.start)||!panel.days.includes(s.end)){
   rows.push({key,reason:"Outside cached dates"});continue;
  }
  const history=Object.entries(menu.targets.equal).filter(([d])=>d>=s.start&&d<=s.end&&
   (s.frequency==="monthly"||Number(d.slice(5,7))%3===1));
  const members=new Set(history.flatMap(([,item])=>Object.keys(item[1])));
  const row={key,members:members.size,fills:history.length};
  const scheduled=run.days.filter((d,i)=>(!i||run.days[i-1].slice(0,7)!==d.slice(0,7))&&
   (s.frequency==="monthly"||Number(d.slice(5,7))%3===1));
  try{
   const plan=signalTargets(panel,menu,s);
   if(plan.to-plan.from+1!==run.days.length||run.days.some((d,i)=>panel.days[plan.from+i]!==d))throw Error("Session calendars differ");
   if(history.length!==scheduled.length||plan.decisions.length!==scheduled.length||
      scheduled.some((d,i)=>plan.decisions[i].fill!==d))throw Error("Rebalance calendars differ");
   row.min=Math.min(...plan.decisions.map(d=>d.valid));
   row.max=Math.max(...plan.decisions.map(d=>d.valid));
   row.selected=new Set(Object.values(plan.targets).flatMap(([,w])=>Object.keys(w))).size;
   row.net=replayTargets({days:run.days,columns:panel.columns,offset:plan.from},plan.targets,run.valuation,run.bp);
   if(row.net.reason)row.reason=row.net.reason;
  }catch(e){row.reason=e.message;}
  rows.push(row);
 }
 return rows;
};
