"use strict";
// Prespecify neighbors from settings only. Train separately for every annual decision.
globalThis.signalTune=async function(panel,menu,run,pause){
 const s=run.settings,grid=[];
 for(const lookback of [s.lookback-21,s.lookback,s.lookback+21]){
  if(lookback<2||lookback>252||lookback<=s.skip)continue;
  for(const count of [s.count-1,s.count,s.count+1])
   if(count>=1&&count<=100)grid.push({...s,lookback,count});
 }
 const folds=await signalForward(panel,menu,grid,run.valuation,run.bp,pause);
 const tests=folds.map(f=>{
  const {train,cut,test,last,valid,score,winner,margin}=f;
  const selected=f.results?.[0],spy=f.results?.[2];
  const fixed=signalTrial(panel,menu,{...s,start:test,end:last},run.valuation,run.bp).net;
  const reason=f.reason||selected?.reason||(valid<2?"Fewer than two training candidates":null);
  const edge=!reason&&Number.isFinite(fixed.cagr)?selected.cagr-fixed.cagr:null;
  return {train,cut,test,last,valid,score,winner,margin,reason,edge,fixed,spyReason:spy?.reason,
   cagr:reason?null:selected.cagr,spy:spy?.cagr};
 });
 const edges=tests.map(f=>f.edge).filter(Number.isFinite).sort((a,b)=>a-b);
 const n=edges.length;
 return {grid,tests,matched:n,ties:edges.filter(v=>Math.abs(v)<=1e-12).length,wins:edges.filter(v=>v>1e-12).length,
  median:n?(edges[Math.floor((n-1)/2)]+edges[Math.floor(n/2)])/2:null};
};
