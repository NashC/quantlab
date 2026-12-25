"use strict";
// The ranking model restarts each test year. The account carries positions across years.
globalThis.signalCarry=function(panel,menu,run,tests,share){
 if(!tests.length)return {reason:"Choose at least 36 months for a complete test."};
 const from=panel.days.indexOf(tests[0].test),to=panel.days.indexOf(tests.at(-1).last);
 const days=panel.days.slice(from,to+1),sample={days,columns:panel.columns,offset:from};
 const targets={},fixed={},equal={};
 let next=from;
 for(const t of tests){
  if(t.reason||!Number.isFinite(t.weight))return {reason:t.test+" · "+(t.reason||"Missing allocation")};
  const end=panel.days.indexOf(t.last);
  if(next<1||panel.days[next]!==t.test||panel.days[next-1]!==t.cut||end<next||t.last>"2020-12-31")
   throw Error("Nonconsecutive annual tests.");
  const plans=signalSleeves(panel,menu,{...run.settings,start:t.test,end:t.last});
  const selected=signalBlendPlan(plans,t.weight);
  Object.assign(targets,selected.targets);Object.assign(equal,selected.equal);
  if(!Object.hasOwn(fixed,"reason")){
   try{Object.assign(fixed,signalBlendPlan(plans,share).targets);}
   catch(e){fixed.reason=e.message;}
  }
  next=end+1;
 }
 const scheduled=days.filter((d,i)=>(!i||days[i-1].slice(0,7)!==d.slice(0,7))&&
  (run.settings.frequency==="monthly"||Number(d.slice(5,7))%3===1));
 if(scheduled.length!==Object.keys(targets).length||scheduled.some(d=>targets[d]?.[0]!==panel.days[panel.days.indexOf(d)-1]))
  throw Error("Continuous target calendar mismatch.");
 const spy={[days[0]]:[panel.days[from-1],{SPY:1}]};
 const accounts=[targets,fixed,equal,spy].map(orders=>{
  if(orders.reason)return {reason:orders.reason};
  const path=[],r=replayTargets(sample,orders,run.valuation,run.bp,path);
  return r.reason?r:{...r,path};
 });
 if(accounts[0].reason)return {reason:accounts[0].reason};
 return {start:days[0],end:days.at(-1),plan:{from,to,targets},accounts};
};
