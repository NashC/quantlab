"use strict";
// Only public experiment inputs cross the loopback connection. Imported
// positions, the blend and its diagnostics live in the browser tab.
(()=>{
// The cache is scoped to the imported weights. Clearing the snapshot releases
// both the replay and its inputs. Reuse only identical selected columns.
const cache=new WeakMap();
function replay(weights,positions,data,entryValue,cash){
 const {symbols,entry,fee_bp,days}=data,n=days.length;
 const inputs=positions.filter(([key])=>key!=="CASH").map(([key,w])=>[w,data.columns[symbols.indexOf(key)]]);
 const prior=cache.get(weights);
 if(prior&&prior.n===n&&prior.entry===entry&&prior.fee_bp===fee_bp&&prior.cash===cash&&
    inputs.length===prior.inputs.length&&inputs.every(([w,col],i)=>w===prior.inputs[i][0]&&col===prior.inputs[i][1]))
  return prior.original;
 const original=new Array(n).fill(10000);
 original.fill(entryValue*cash,entry);
 for(const [w,encoded] of inputs){
  const bytes=Uint8Array.from(atob(encoded),c=>c.charCodeAt(0));
  const v=new DataView(bytes.buffer);
  if(bytes.length!==(n-entry-1)*8)throw Error("Incomplete holding history.");
  let value=entryValue*w;
  original[entry]+=value;
  for(let i=entry+1;i<n;i++){
   const change=v.getFloat64((i-entry-1)*8,true);
   if(!Number.isFinite(change)||change<=-1)throw Error("Invalid holding return.");
   value*=1+change;
   original[i]+=value;
  }
 }
 cache.set(weights,{inputs,n,entry,fee_bp,cash,original});
 return original;
}

// Use actual drifting capital, including idle cash. Each sleeve contributes
// annualized covariance with the portfolio divided by portfolio volatility.
function risk(path,original,strategy,x,analytics){
 if(path.length<3)return {volatility:null,holdingsRisk:null,strategyRisk:null};
 let mean=0,means=0,sum=0,cross=0;
 let avgH=0,avgS=0,sqH=0,sqS=0,joint=0,avgSlope=0,slopeCov=0;
 for(let i=1;i<path.length;i++){
  const s=x*(strategy[i]-strategy[i-1])/path[i-1];
  const h=(1-x)*(original[i]-original[i-1])/path[i-1];
  const r=s+h,delta=r-mean,ds=s-means;
  mean+=delta/i;means+=ds/i;
  sum+=delta*(r-mean);
  cross+=ds*(r-mean);
  if(analytics){
   const h0=original[i-1],s0=strategy[i-1];
   const rh=(original[i]-h0)/h0,rs=(strategy[i]-s0)/s0;
   const dh=rh-avgH,dt=rs-avgS;
   avgH+=dh/i;avgS+=dt/i;
   sqH+=dh*(rh-avgH);sqS+=dt*(rs-avgS);joint+=dh*(rs-avgS);
   // Differentiate V[i]/V[i-1] for V=(1-x)H+xS. The previous
   // capital changes with x even if the initial cash amount is fixed.
   const slope=(rs-rh)*(h0/path[i-1])*(s0/path[i-1]);
   const dSlope=slope-avgSlope;
   avgSlope+=dSlope/i;slopeCov+=dSlope*(r-mean);
  }
 }
 const volatility=Math.sqrt(252*Math.max(0,sum)/(path.length-2));
 if(analytics){
  const hVol=Math.sqrt(252*Math.max(0,sqH)/(path.length-2));
  const sVol=Math.sqrt(252*Math.max(0,sqS)/(path.length-2));
  if(hVol>=1e-12&&sVol>=1e-12)
   analytics.correlation=Math.max(-1,Math.min(1,joint/Math.sqrt(sqH)/Math.sqrt(sqS)));
  analytics.diversification=(1-x)*hVol+x*sVol-volatility;
  if(volatility>=1e-12)analytics.marginalRisk=volatility*slopeCov/sum;
 }
 if(volatility<1e-12)return {volatility:0,holdingsRisk:0,strategyRisk:0};
 const strategyRisk=volatility*cross/sum;
 return {volatility,holdingsRisk:volatility-strategyRisk,strategyRisk};
}

globalThis.estimateImpact=function(snapshot, data, allocation, onPaths){
 if(!Number.isFinite(allocation)||allocation<0||allocation>1)throw Error("Choose an allocation from 0 to 100%.");
 const {days,symbols,fee_bp,entry,strategy,charges,turnover,initial}=data;
 if(days.length<2||days.length!==strategy.length||entry<0||entry>=days.length||
    !Number.isInteger(entry)||!Number.isFinite(charges)||charges<0||
    !strategy.every(v=>Number.isFinite(v)&&v>0)||!turnover.every(([i,v],j)=>Number.isInteger(i)&&
       (j===0?i===entry:i>turnover[j-1][0])&&i<days.length&&Number.isFinite(v)&&v>=0))
  throw Error("Check strategy dates, values and trades.");
 const positions=Object.entries(snapshot.weights);
 const missing=positions.filter(([k])=>k!=="CASH"&&!symbols.includes(k));
 if(missing.length)throw Error("No matching history in the selected experiment for "+missing.map(([s])=>s).join(", ")+". No positions were dropped.");
 if(positions.some(([,w])=>!Number.isFinite(w)||w<0)||Math.abs(positions.reduce((s,[,w])=>s+w,0)-1)>1e-8)
  throw Error("Invalid holdings weights.");
 const rate=fee_bp/10000, cash=snapshot.weights.CASH??0;
 const entryValue=10000/(1+(1-cash)*rate);
 const original=replay(snapshot.weights,positions,data,entryValue,cash);
 const overlap=positions.reduce((sum,[k,w])=>k==="CASH"?sum:sum+Math.min(w,initial[k]??0),0);
 const daysElapsed=(Date.parse(days.at(-1))-Date.parse(days[0]))/86400000;
 function summary(x,analytics){
  const path=original.map((v,i)=>(1-x)*v+x*strategy[i]);
  let peak=10000,dd=0;
  for(const v of path){
   if(!Number.isFinite(v)||v<=0)throw Error("Invalid net path.");
   peak=Math.max(peak,v);dd=Math.max(dd,1-v/peak);
  }
  if(analytics && onPaths)onPaths({days:days.slice(entry),baseline:Array.from(original.slice(entry)),funded:Array.from(path.slice(entry))});
  const cap=new Map();
  for(const [k,w] of positions)cap.set(k,(1-x)*entryValue*w);
  for(const [k,w] of Object.entries(initial))cap.set(k,(cap.get(k)||0)+x*strategy[entry]*w);
  const capital=path[entry];
  const risky=[...cap].filter(([k])=>k!=="CASH").map(([,v])=>v/capital);
  const baseTrade=(1-x)*entryValue*(1-cash)/10000;
  const traded=turnover.reduce((sum,[i,amount])=>{
   const before=i===entry?10000:path[i]+x*amount*rate;
   return sum+x*amount/before;
  },baseTrade);
  return {...risk(path,original,strategy,x,analytics),end:path.at(-1),cagr:(path.at(-1)/10000)**(365.25/daysElapsed)-1,drawdown:dd,
   largest:Math.max(0,...risky),cost:(1-x)*(10000-entryValue)+x*charges,turnover:traded};
 }
 const stats={correlation:null,marginalRisk:null,diversification:null};
 const baseline=summary(0),funded=summary(allocation,stats);
 funded.marginalRisk=stats.marginalRisk;
 funded.diversification=stats.diversification;
 return {overlap,correlation:stats.correlation,baseline,funded};
};
})();
