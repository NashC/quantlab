"use strict";
globalThis.signalSleeves=function(panel,menu,s){
 const plans=["momentum","volatility"].map(rule=>{
  try{return signalTargets(panel,menu,{...s,rule,skip:rule==="momentum"?s.skip:0});}
  catch(e){return {reason:e.message};}
 });
 return plans;
};
globalThis.signalBlendPlan=function(plans,share){
 if(!Number.isFinite(share)||share<0||share>1)throw Error("Momentum weight must be between 0 and 100%.");
 if(plans.length!==2)throw Error("Expected two sleeves.");
 const active=plans.map((plan,i)=>({plan,w:i?1-share:share})).filter(x=>x.w>0);
 for(const {plan} of active)if(plan.reason)throw Error(plan.reason);
 const {from,to,equal,targets:base}=active[0].plan,targets={};
 const dates=Object.keys(base);
 if(!dates.length||active.some(({plan})=>plan.from!==from||plan.to!==to||Object.keys(plan.targets).length!==dates.length))
  throw Error("Sleeve schedules differ.");
 for(const day of dates){
  const signal=base[day][0],weights=new Map();
  for(const {plan,w} of active){
   const item=plan.targets[day];
   if(item?.[0]!==signal)throw Error("Unmatched sleeve on "+day);
   const values=Object.values(item[1]);
   if(values.some(x=>!Number.isFinite(x)||x<=0)||Math.abs(values.reduce((a,b)=>a+b,0)-1)>1e-10)
    throw Error("Invalid sleeve allocation on "+day);
   for(const [k,v] of Object.entries(item[1]))weights.set(k,(weights.get(k)||0)+v*w);
  }
  if(Math.abs([...weights.values()].reduce((a,b)=>a+b,0)-1)>1e-10||[...weights.values()].some(v=>!Number.isFinite(v)||v<=0))
   throw Error("Unfunded blend on "+day);
  targets[day]=[signal,Object.fromEntries([...weights].sort(([a],[b])=>a<b?-1:a>b?1:0))];
 }
 return {from,to,equal,targets};
};
globalThis.signalBlendNet=function(panel,plans,share,run,controls=false){
 try{
  const plan=signalBlendPlan(plans,share);
  if(controls)return compareSignals(panel,plan,run.valuation,run.bp);
  return replayTargets({days:panel.days.slice(plan.from,plan.to+1),columns:panel.columns,offset:plan.from},plan.targets,run.valuation,run.bp);
 }catch(e){return controls?[{reason:e.message}]:{reason:e.message};}
};
