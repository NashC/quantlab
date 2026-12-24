"use strict";
globalThis.signalForward=async function(panel,menu,grid,valuation,bp,pause=async()=>{},inspect){
 const {start,end}=grid[0],folds=[];
 const months=Object.keys(menu.counts).sort().filter(d=>d>=start&&d<=end);
 const index=d=>Number(d.slice(0,4))*12+Number(d.slice(5,7));
 const lastIndex=panel.days.indexOf(end);
 if(end>"2020-12-31"||lastIndex<0||panel.days[lastIndex+1]?.slice(0,7)===end.slice(0,7)||
    months.length!==index(end)-index(start)+1||months[0]!==start||
    months.some((d,i)=>index(d)!==index(start)+i||!panel.days.includes(d))||
    grid.some(s=>s.start!==start||s.end!==end))
  throw Error("Use a common window with consecutive scheduled months and a complete final month.");
 const prior=d=>panel.days[panel.days.indexOf(d)-1];
 for(let i=0;i+36<=months.length;i+=12){
  await pause();
  const train=months[i],cut=prior(months[i+24]),test=months[i+24],last=months[i+36]?prior(months[i+36]):end;
  const fold={train,cut,test,last};
  folds.push(fold);
  const pool=[];
  for(const s of grid){
   await pause();
   const trial=signalTrial(panel,menu,{...s,start:train,end:cut},valuation,bp);
   if(Number.isFinite(trial.net.cagr))pool.push(trial);
  }
  fold.valid=pool.length;
  if(!pool.length){fold.reason="No available training run";continue;}
  const win=pool.sort((a,b)=>b.net.cagr-a.net.cagr||a.net.drawdown-b.net.drawdown||
   a.s.lookback-b.s.lookback||a.s.count-b.s.count)[0];
  fold.margin=pool.length>1?win.net.cagr-pool[1].net.cagr:null;
  fold.winner=win.s;fold.score=win.net.cagr;
  const ranking=new Map();
  let plan;
  try{
   fold.ties=[];
   plan=signalTargets(panel,menu,{...win.s,start:test,end:last},(fill,scored,weights)=>{
    if(inspect)ranking.set(fill,scored);
    for(const pair of signalTies(scored,weights))fold.ties.push({fill,...pair});
   });
   fold.results=compareSignals(panel,plan,valuation,bp);
  }catch(e){fold.reason=e.message;}
  if(inspect&&fold.results)inspect(fold,plan,ranking);
 }
 return folds;
};
