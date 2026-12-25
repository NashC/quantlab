"use strict";
// Long-only capped minimum variance via budget-neutral pair transfers.
globalThis.signalMinWeights=function(cov,cap){
 const n=cov.length;
 if(!n||!Number.isFinite(cap)||cap<=0||cap>1||n*cap<1-1e-12)throw Error("Cap cannot fund all selected positions.");
 const w=Array(n).fill(1/n),g=cov.map(row=>row.reduce((a,b)=>a+b,0)/n);
 const scale=Math.max(...cov.map((row,i)=>row[i]));
 if(!cov.every((row,i)=>row.length===n&&row.every(Number.isFinite)&&row[i]>1e-20))throw Error("Invalid risk estimate.");
 // Require a symmetric positive definite estimate before using pairwise descent.
 const L=Array.from({length:n},()=>new Float64Array(n));
 for(let i=0;i<n;i++)for(let j=0;j<=i;j++){
  if(Math.abs(cov[i][j]-cov[j][i])>scale*1e-12)throw Error("Asymmetric covariance estimate.");
  let v=cov[i][j];
  for(let k=0;k<j;k++)v-=L[i][k]*L[j][k];
  if(i===j&&!(v>0))throw Error("Covariance must be positive definite.");
  L[i][j]=i===j?Math.sqrt(v):v/L[j][j];
 }
 for(let step=0;step<10000;step++){
  let sell=-1,buy=-1;
  for(let i=0;i<n;i++){
   if(w[i]>1e-13&&(sell<0||g[i]>g[sell]))sell=i;
   if(cap-w[i]>1e-13&&(buy<0||g[i]<g[buy]))buy=i;
  }
  if(buy<0||g[sell]-g[buy]<=scale*1e-10)return w;
  const spread=cov[sell][sell]+cov[buy][buy]-2*cov[sell][buy];
  if(!(spread>0))throw Error("Invalid covariance spread.");
  const move=Math.min(w[sell],cap-w[buy],(g[sell]-g[buy])/spread);
  w[sell]-=move;w[buy]+=move;
  for(let i=0;i<n;i++)g[i]+=move*(cov[i][buy]-cov[i][sell]);
 }
 throw Error("Minimum variance did not converge.");
};
globalThis.signalMinAccount=async function(panel,run,profile,pause){
 try{
  const from=panel.days.indexOf(run.days[0]);
  if(from<1||run.days.at(-1)>"2020-12-31"||run.days.some((d,i)=>panel.days[from+i]!==d))
   throw Error("Unmatched optimization dates.");
  const fills=run.days.filter((d,i)=>(!i||d.slice(0,7)!==run.days[i-1].slice(0,7))&&
   (run.settings.frequency==="monthly"||Number(d.slice(5,7))%3===1));
  if(!fills.length||fills.length!==Object.keys(run.targets).length||fills.some(d=>!Object.hasOwn(run.targets,d)))
   throw Error("Incomplete optimization schedule.");
  const orders={};let peak=0;
  for(const [fill,[signal,target]] of Object.entries(run.targets)){
   if(Object.keys(orders).length%6===0)await pause();
   const i=panel.days.indexOf(fill),codes=Object.keys(target);
   if(signal!==panel.days[i-1])throw Error("Unmatched signal date.");
   const {cov}=signalEstimate(panel,codes,i,profile.window,.2);
   const w=signalMinWeights(cov,profile.cap);
   peak=Math.max(peak,...w);
   orders[fill]=[signal,Object.fromEntries(codes.map((k,j)=>[k,w[j]]).filter(([,v])=>v>0))];
  }
  const net=replayTargets({days:run.days,columns:panel.columns,offset:panel.days.indexOf(run.days[0])},orders,run.valuation,run.bp);
  if(net.reason)throw Error(net.reason);
  return {net,peak,fills:Object.keys(orders).length,last:Object.entries(orders).at(-1)};
 }catch(e){if(e.message==="Cancelled")throw e;return {reason:e.message};}
};
