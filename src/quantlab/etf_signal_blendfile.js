"use strict";
globalThis.signalBlendConfig=function({share,limit,cap}){
 if(![share,limit,cap].every(Number.isFinite)||share<0||share>1||limit<.0001||limit>1||cap<.0001||cap>1)
  throw Error("Choose 0–100% momentum and positive limits up to 100%.");
 return {share,limit,cap};
};
globalThis.signalBlendReport=async function(run,config,accounts,tests,history,carry,attribution,risk,version=2){
 const {subset,menu,settings,bp,valuation,results,targets}=run;
 const signal=await signalRecord({subset,menu,settings,bp,valuation,results,targets});
 const summary=({path,...net})=>net;
 const continuous=carry.reason?{reason:carry.reason}:{start:carry.start,end:carry.end,
  accounts:carry.accounts.map(summary),labels:["Selected","Fixed","Equal","SPY"]};
 const {monthly,...totals}=attribution||{};
 const {path,capped,volScaled,...controls}=risk||{};
 const report={version,type:"portfolio-blend",signal,config,accounts:accounts.map(([k,r])=>[k,summary(r)]),
  tests,history,continuous,attribution:attribution?totals:null,risk:risk?controls:null};
 if(version===2){
  report.paths=await signalMemoCheck([accounts.map(([,r])=>r.path),carry.accounts?.map(r=>r.path),path]);
  if(monthly)report.monthly=monthly;
  if(path)report.interventions={capped,volScaled};
 }
 return {report,check:await signalMemoCheck(report)};
};
globalThis.readBlendReport=async function(file,pack){
 if(!file||file.size>1000000)throw Error("Choose a portfolio blend report below 1 MB.");
 const {report,check}=JSON.parse(await file.text());
 if(![1,2].includes(report?.version)||report.type!=="portfolio-blend"||await signalMemoCheck(report)!==check)
  throw Error("Portfolio report checksum mismatch.");
 const config=signalBlendConfig(report.config);
 const run=await verifySignal(new Blob([JSON.stringify(report.signal)]),pack);
 return {config,run,check,version:report.version};
};
