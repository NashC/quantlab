"use strict";
globalThis.signalTargets=function(panel,menu,settings,inspect,scoreOverride){
 const {rule,lookback,skip,count,buffer,frequency,start,end}=settings;
 const integer=(n,a,b)=>Number.isInteger(n)&&n>=a&&n<=b;
 if(!integer(lookback,2,252)||!integer(count,1,100)||!integer(buffer,0,100)||
    !["momentum","volatility"].includes(rule)||!["monthly","quarterly"].includes(frequency))
  throw Error("Check the signal, lookback, position count and retention buffer.");
 if(rule==="momentum"&&!integer(skip,0,lookback-1))throw Error("Choose a whole skip smaller than the lookback.");
 const from=panel.days.indexOf(start),to=panel.days.indexOf(end);
 if(from<lookback||to<=from||end>"2020-12-31"||!menu.counts[start])
  throw Error("Select a scheduled start after the lookback and a later end date.");
 const targets={},equal={},decisions=[];
 let prior=new Set();
 for(const fill of Object.keys(menu.counts).sort()){
  if(fill<start||fill>end)continue;
  if(frequency==="quarterly"&&!["01","04","07","10"].includes(fill.slice(5,7)))continue;
  const i=panel.days.indexOf(fill);
  const [signal,members]=menu.targets.equal[fill];
  if(i<lookback||signal!==panel.days[i-1])throw Error("Signal date and previous close differ.");
  const scored=[];
  for(const code of Object.keys(members)){
   const series=panel.columns[code];
   const score=scoreOverride?scoreOverride(series,i,lookback):rule==="momentum"?signalMomentum(series,i,lookback,skip):signalVolatility(series,i,lookback);
   if(Number.isFinite(score))scored.push({code,score});
  }
  if(scored.length<count)throw Error("Only "+scored.length+" valid signals on "+signal+". Reduce the position count.");
  scored.sort((a,b)=>(rule==="momentum"?b.score-a.score:a.score-b.score)||(a.code<b.code?-1:a.code>b.code?1:0));
  scored.forEach((r,index)=>r.rank=index+1);
  const selected=scored.slice(0,count+buffer).filter(r=>prior.has(r.code));
  const names=new Set(selected.map(r=>r.code));
  for(const r of scored){
   if(selected.length===count)break;
   if(!names.has(r.code))selected.push(r);
  }
  const weights=Object.fromEntries(selected.map(r=>[r.code,1/count]));
  if(inspect)inspect(fill,scored,weights);
  targets[fill]=[signal,weights];equal[fill]=[signal,members];
  decisions.push({signal,fill,eligible:Object.keys(members).length,valid:scored.length,
   selected:selected.sort((a,b)=>a.rank-b.rank).map(r=>({...r,held:prior.has(r.code)}))});
  prior=new Set(Object.keys(weights));
 }
 if(!Object.hasOwn(targets,start))throw Error("Quarterly starts must be in January, April, July or October.");
 return {from,to,targets,equal,decisions};
};
