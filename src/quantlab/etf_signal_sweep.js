"use strict";
globalThis.signalSearch=async function(panel,menu,options,pause){
 const {looks,sizes,frequency,bp}=options;
 if(!Number.isFinite(bp)||bp<0||bp>100||!["monthly","quarterly"].includes(frequency))throw Error("Check schedule and trading cost.");
 const grid=signalGrid({rule:"momentum",frequency,buffer:0,skip:0},looks,sizes);
 const warm=Math.max(...grid.map(s=>s.lookback));
 const months=Object.keys(menu.counts).sort().filter(d=>panel.days.indexOf(d)>=warm&&
  (frequency==="monthly"||Number(d.slice(5,7))%3===1));
 const perYear=frequency==="monthly"?12:4;
 if(months.length<4*perYear||panel.days.at(-1)>"2020-12-31")throw Error("At least four complete years required.");
 const start=months[0],test=months.at(-2*perYear),cut=panel.days[panel.days.indexOf(test)-1],end=panel.days.at(-1);
 const rows=[];
 for(const rule of ["momentum","volatility","reversal","downside"]){
  for(const base of grid){
   await pause();
   const s={...base,rule,start,end:cut},row={s};rows.push(row);
   try{
    const plan=signalFamilyPlan(panel,menu,s);
    const r=replayTargets({days:panel.days.slice(plan.from,plan.to+1),columns:panel.columns,offset:plan.from},plan.targets,"strict",bp);
    if(r.reason)row.reason=r.reason;else row.net=r;
   }catch(e){row.reason=e.message;}
  }
 }
 const valid=rows.filter(r=>Number.isFinite(r.net?.cagr)).sort((a,b)=>b.net.cagr-a.net.cagr||
  a.net.drawdown-b.net.drawdown||a.s.lookback-b.s.lookback||a.s.count-b.s.count);
 const result={rows,start,cut,test,end,valid:valid.length};
 if(valid.length<2)return {...result,reason:"Fewer than two valid training results."};
 const winner=valid[0].s;result.winner=winner;
 try{
  const plan=signalFamilyPlan(panel,menu,{...winner,start:test,end});
  result.results=compareSignals(panel,plan,"strict",bp);
  result.days=panel.days.slice(plan.from,plan.to+1);
  result.reason=result.results[0].reason;
 }catch(e){result.reason=e.message;}
 return result;
};
