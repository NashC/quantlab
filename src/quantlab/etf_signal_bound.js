"use strict";
// Pair transfers keep the budget fixed. Stop only at a bounded simplex optimum.
globalThis.signalBound=function(cov,cap,blend){
 if(!Number.isFinite(cap)||cap<.25||cap>1||!Number.isFinite(blend)||blend<0||blend>1)
  throw Error("Choose a sleeve cap of 25–100% and a blend of 0–100%.");
 const ids=[0,1,2,3],dot=(row,x)=>row.reduce((a,v,i)=>a+v*x[i],0);
 const u=signalSolve(cov,ids,"Minimum variance");
 const w=Math.max(...u)<=cap?u:ids.map(()=>.25);
 const scale=Math.max(...ids.map(i=>cov[i][i]));
 for(let step=0;step<5000;step++){
  const g=cov.map(row=>dot(row,w));
  const i=ids.filter(k=>w[k]>1e-13).sort((a,b)=>g[b]-g[a])[0];
  const j=ids.filter(k=>w[k]<cap-1e-13).sort((a,b)=>g[a]-g[b])[0];
  if(j===undefined||g[i]-g[j]<=scale*1e-11){
   const weights=w.map((x,k)=>x*blend+(1-blend)*[.6,.4,0,0][k]);
   const parts=cov.map((row,k)=>weights[k]*dot(row,weights)),variance=parts.reduce((a,b)=>a+b);
   return {sleeve:w,weights,risk:parts.map(x=>x/variance)};
  }
  const amount=Math.min(w[i],cap-w[j],(g[i]-g[j])/(cov[i][i]+cov[j][j]-2*cov[i][j]));
  w[i]-=amount;w[j]+=amount;
 }
 throw Error("Bounded allocation failed to converge.");
};
globalThis.signalFunded=function(panel,menu,run,cap,blend){
 const fills=Object.keys(run.targets);
 if(!fills.length||fills[0]!==run.days[0]||run.days.at(-1)>"2020-12-31"||
    fills.some((d,j)=>!run.days.includes(d)||(j&&d<=fills[j-1])))throw Error("Invalid blend schedule.");
 if(blend===0){
  const from=panel.days.indexOf(run.days[0]);
  const [base]=signalPassive(panel,menu,{from,to:from+run.days.length-1,targets:run.targets},[["60/40",{SPY:.6,AGG:.4}]]);
  if(base.reason)throw Error(base.reason);
  return {orders:base.orders,last:null};
 }
 const codes=["SPY","AGG","GLD","EFA"],orders={};
 let last;
 for(const [fill,[signal]] of Object.entries(run.targets)){
  const i=panel.days.indexOf(fill),item=menu.targets.equal[fill];
  if(signal!==panel.days[i-1]||item?.[0]!==signal||codes.some(k=>!(item[1][k]>0)))
   throw Error("Missing dated membership on "+fill);
  const {cov}=signalEstimate(panel,codes,i,252,.2);
  const r=signalBound(cov,cap,blend);
  orders[fill]=[signal,Object.fromEntries(codes.map((k,j)=>[k,r.weights[j]]).filter(([,x])=>x>0))];
  last={...r,fill,signal,codes};
 }
 return {orders,last};
};
