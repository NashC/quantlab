"use strict";
// Apply returns to prior closing holdings before each fill. Separate actual fees.
globalThis.signalContributions=function(panel,plan,result,valuation){
 if(!result?.path)return null;
 if(result.path.length!==plan.to-plan.from+1||!result.path.every(Number.isFinite)||!Number.isFinite(result.fees))
  throw Error("Expected a complete net path and fees.");
 const months=new Map(),positions=new Map();
 let fees=0,prior=1;
 for(let i=plan.from;i<=plan.to;i++){
  const day=panel.days[i],month=day.slice(0,7),target=plan.targets[day]?.[1];
  const nav=result.path[i-plan.from];
  if(!months.has(month))months.set(month,{month,opening:prior,fees:0,byFund:new Map()});
  const row=months.get(month);
  let pre=i===plan.from?1:0;
  for(const [code,value] of positions){
   const raw=panel.columns[code][i];
   const change=typeof raw==="number"?raw:raw!==null?raw[0]:
    valuation==="loss"&&target&&!Object.hasOwn(target,code)?-1:0;
   const pnl=value*change;
   row.byFund.set(code,(row.byFund.get(code)||0)+pnl);
   positions.set(code,value+pnl);pre+=value+pnl;
  }
  if(target){
   const fee=pre-nav;
   if(fee< -1e-10)throw Error("Negative implied fee.");
   row.fees+=Math.max(0,fee);fees+=Math.max(0,fee);
   positions.clear();
   for(const [code,weight] of Object.entries(target))positions.set(code,weight*nav);
  }else if(Math.abs(pre-nav)>1e-10)throw Error("Position values differ from the replay.");
  prior=row.closing=nav;
 }
 if(!Number.isFinite(fees)||Math.abs(fees-result.fees)>1e-9)throw Error("Attribution fees differ from replay.");
 for(const r of months.values()){
  const pnl=Array.from(r.byFund.values()).reduce((a,b)=>a+b,0);
  if(!Number.isFinite(pnl)||Math.abs(r.closing-r.opening-pnl+r.fees)>1e-9)
   throw Error("Monthly contributions do not reconcile.");
 }
 return Array.from(months.values(),r=>({...r,byFund:Object.fromEntries(r.byFund)}));
};
