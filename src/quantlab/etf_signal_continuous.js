"use strict";
globalThis.signalContinuous=function(panel,menu,folds,run,percent){
 if(!folds.length)throw Error("At least one complete test window is required.");
 const {valuation,bp,settings}=run,start=folds[0].test,end=folds.at(-1).last;
 const from=panel.days.indexOf(start),to=panel.days.indexOf(end);
 if(from<1||to<=from||end>"2020-12-31"||panel.days[to+1]?.slice(0,7)===end.slice(0,7))
  throw Error("Invalid continuous test window.");
 if(!["monthly","quarterly"].includes(settings.frequency))throw Error("Invalid rebalance schedule.");
 const month=d=>Number(d.slice(0,4))*12+Number(d.slice(5,7));
 const calendar={},selected={};
 let next=from,reason=null;
 for(const fold of folds){
  if(panel.days[next]!==fold.test||panel.days.indexOf(fold.last)<next)throw Error("Nonconsecutive test windows.");
  if(month(fold.last)-month(fold.test)!==11||month(panel.days[next-1])===month(fold.test))
   throw Error("Expected complete 12-month test windows.");
  next=panel.days.indexOf(fold.last)+1;
  if(!fold.results?.[0]||fold.results[0].reason||!fold.composition?.length)
   reason=reason||fold.test+" · "+(fold.reason||fold.results?.[0]?.reason||"Missing strategy");
  for(const x of fold.composition||[]){
   const w=Object.values(x.weights);
   if(x.fill<fold.test||x.fill>fold.last||selected[x.fill]||w.some(v=>!Number.isFinite(v)||v<=0)||
     Math.abs(w.reduce((a,b)=>a+b,0)-1)>1e-10)reason=reason||"Invalid strategy fill "+x.fill;
   selected[x.fill]=[x.signal,x.weights];
  }
 }
 const days=panel.days.slice(from,to+1),sample={days,columns:panel.columns,offset:from};
 for(const [i,day] of days.entries()){
  if(i&&(day<=days[i-1]||month(day)>month(days[i-1])+1))throw Error("Missing or unordered month in continuous history.");
  if(i&&days[i-1].slice(0,7)===day.slice(0,7))continue;
  if(settings.frequency==="quarterly"&&!(Number(day.slice(5,7))%3===1))continue;
  const signal=panel.days[from+i-1];
  if(menu.targets.equal[day]?.[0]!==signal)throw Error("Missing scheduled fill "+day);
  calendar[day]=[signal,{}];
  if(selected[day]?.[0]!==signal)reason=reason||"Missing strategy fill "+day;
 }
 if(!calendar[start])throw Error("Start must be a scheduled fill.");
 if(Object.keys(calendar).length!==Object.keys(selected).length)reason=reason||"Unmatched target dates";
 const mixes=signalMixes(percent);
 const inputs=[{name:"SPY",orders:{[start]:[panel.days[from-1],{SPY:1}]}},
  {name:"Walk-forward",orders:selected,reason},
  ...signalPassive(panel,menu,{from,to,targets:calendar},mixes)];
 const rows=inputs.map(({name,orders,reason})=>{
  if(reason)return {name,reason};
  const path=[];
  try{
   const net=replayTargets(sample,orders,valuation,bp,path);
   if(net.reason)return {name,reason:net.reason};
   return {name,path,net:{...net,...signalRatios(path,net.cagr)}};
  }catch(e){return {name,reason:e.message};}
 });
 if(rows[0].path)for(const row of rows)if(row.path)
  row.rolling=[36,60].map(n=>signalRolling(days,row.path,rows[0].path,n));
 return {start,end,days,mixes,rows};
};
