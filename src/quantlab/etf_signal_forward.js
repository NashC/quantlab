"use strict";
globalThis.signalForward=async function(panel,menu,grid,valuation,bp,pause=async()=>{}){
 const {start,end}=grid[0],folds=[];
 const months=Object.keys(menu.counts).sort().filter(d=>d>=start&&d<=end);
 const prior=d=>panel.days[panel.days.indexOf(d)-1];
 for(let i=0;i+36<=months.length;i+=12){
  await pause();
  const train=months[i],cut=prior(months[i+24]),test=months[i+24],last=months[i+36]?prior(months[i+36]):end;
  const fold={train,cut,test,last};
  folds.push(fold);
  const pool=grid.map(s=>signalTrial(panel,menu,{...s,start:train,end:cut},valuation,bp))
   .filter(r=>Number.isFinite(r.net.cagr));
  fold.valid=pool.length;
  if(!pool.length){fold.reason="No available training run";continue;}
  const win=pool.sort((a,b)=>b.net.cagr-a.net.cagr||a.net.drawdown-b.net.drawdown||
   a.s.lookback-b.s.lookback||a.s.count-b.s.count)[0];
  fold.winner=win.s;fold.score=win.net.cagr;
  try{
   const plan=signalTargets(panel,menu,{...win.s,start:test,end:last});
   fold.results=compareSignals(panel,plan,valuation,bp);
  }catch(e){fold.reason=e.message;}
 }
 return folds;
};
