"use strict";
globalThis.signalPairedPaths=function(run){
 const [strategy,,spy]=run.results;
 if(strategy?.reason||spy?.reason)throw Error(strategy?.reason||spy?.reason);
 if(run.days.length<2||run.days.some((d,i)=>typeof d!=="string"||!/^\d{4}-\d{2}-\d{2}$/.test(d)||!Number.isFinite(Date.parse(d))||new Date(d).toISOString().slice(0,10)!==d||(i&&d<=run.days[i-1])))
  throw Error("Expected ordered, distinct session dates.");
 if(run.days.at(-1)>"2020-12-31"||![strategy,spy].every(r=>r?.path?.length===run.days.length&&r.path.every(v=>Number.isFinite(v)&&v>0)))
  throw Error("Matching positive daily paths are required.");
 return [strategy.path,spy.path];
};
// The close-to-close return ending at i is classified using data through i-1.
globalThis.signalRegimes=function(panel,run){
 const [a,b]=signalPairedPaths(run),from=panel.days.indexOf(run.days[0]);
 if(from<0||run.days.some((d,j)=>panel.days[from+j]!==d))throw Error("Unmatched regime dates.");
 const groups=new Map();let previous;
 for(let j=1;j<a.length;j++){
  const i=from+j,market=panel.columns.SPY||[];
  const trend=i>=126?signalMomentum(market,i,126,0):null;
  const vol=i>=63?signalVolatility(market,i,63):null;
  const state=!Number.isFinite(trend)||!Number.isFinite(vol)?"Unknown":(trend>=0?"Up":"Down")+(vol>=.2?" · high vol":" · low vol");
  if(!groups.has(state))groups.set(state,{state,n:0,episodes:0,total:0,benchmark:0,wins:0});
  const row=groups.get(state),x=a[j]/a[j-1]-1,y=b[j]/b[j-1]-1;
  if(previous!==state)row.episodes++;previous=state;
  row.n++;row.total+=x;row.benchmark+=y;if(x>y+1e-12)row.wins++;
 }
 return [...groups.values()].map(r=>({state:r.state,n:r.n,episodes:r.episodes,mean:r.total/r.n,spy:r.benchmark/r.n,
  edge:(r.total-r.benchmark)/r.n,winRate:r.wins/r.n}));
};
