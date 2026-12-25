"use strict";
globalThis.signalValidation=async function(panel,menu,run,rows,pause){
 // Do not filter on full-period results, even for trials that later became unpriced.
 const grid=rows.map(r=>r.settings);
 const folds=await signalForward(panel,menu,grid,run.valuation,run.bp,pause);
 const summary=signalMatched(folds);
 const tests=folds.map(f=>{
  const {train,cut,test,last,valid,winner,reason}=f;
  const net=f.results?.map(({path,...metrics})=>metrics);
  return {train,cut,test,last,valid,winner,reason,net};
 });
 return {tests,summary};
};
