"use strict";
globalThis.signalSearchCalendar=function(panel,menu,warm,frequency){
 if(!["monthly","quarterly"].includes(frequency))throw Error("Check schedule.");
 const calendar=panel.days.filter((d,i)=>!i||d.slice(0,7)!==panel.days[i-1].slice(0,7));
 const month=d=>12*Number(d.slice(0,4))+Number(d.slice(5,7));
 if(!calendar.length||panel.days.some((d,i)=>i&&d<=panel.days[i-1])||
    calendar.at(-1).slice(5,7)!=="12"||calendar.length!==Object.keys(menu.counts).length||
    calendar.some((d,i)=>month(d)!==month(calendar[0])+i||!menu.counts[d]||
     (i&&menu.targets.equal[d]?.[0]!==panel.days[panel.days.indexOf(d)-1])))
  throw Error("Expected consecutive monthly decisions with matching prior closes through December.");
 const months=calendar.filter(d=>panel.days.indexOf(d)>=warm&&
  (frequency==="monthly"||Number(d.slice(5,7))%3===1));
 const perYear=frequency==="monthly"?12:4;
 if(panel.days.at(-1)>"2020-12-31")throw Error("Outside the discovery period.");
 if(months.length<4*perYear)throw Object.assign(Error("At least four complete years required."),{code:"SHORT_WINDOW"});
 const start=months[0],test=months.at(-2*perYear),cut=panel.days[panel.days.indexOf(test)-1],end=panel.days.at(-1);
 return {start,test,cut,end,months};
};
globalThis.signalSearch=async function(panel,menu,options,pause){
 const {looks,sizes,frequency,bp}=options;
 if(!Number.isFinite(bp)||bp<0||bp>100||!["monthly","quarterly"].includes(frequency))throw Error("Check schedule and trading cost.");
 const grid=signalGuideGrid(frequency,looks,sizes,options.fixed);
 const warm=Math.max(...grid.map(s=>s.lookback));
 const {start,test,cut,end}=signalSearchCalendar(panel,menu,warm,frequency);
 const rows=[];
 for(const rule of options.fixed?[options.fixed]:["momentum","volatility","reversal","downside"]){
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
 if(options.fixed&&!valid.length)return {...result,reason:rows[0].reason||"Fixed rule unavailable."};
 if(!options.fixed&&valid.length<2)return {...result,reason:"Fewer than two valid training results."};
 const winner=valid[0].s;result.winner=winner;
 if(!options.fixed){
  result.lead=valid[0].net.cagr-valid[1].net.cagr;
  result.runnerUp=valid[1].s;
 }
 try{
  const plan=signalFamilyPlan(panel,menu,{...winner,start:test,end});
  result.first=plan.decisions[0];
  result.results=compareSignals(panel,plan,"strict",bp);
  result.days=panel.days.slice(plan.from,plan.to+1);
  result.reason=result.results[0].reason;
 }catch(e){result.reason=e.message;}
 return result;
};
