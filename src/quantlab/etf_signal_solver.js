"use strict";
// Four assets. Enumerate every long-only face for variance and zero-hurdle Sharpe.
globalThis.signalSolve=function(cov,means,method){
 const n=means.length,ids=means.map((_,i)=>i);
 if(n!==4||cov.length!==n||!means.every(Number.isFinite)||!["Minimum variance","Maximum Sharpe","Risk parity"].includes(method))
  throw Error("Invalid optimization inputs.");
 const dot=(x,y)=>x.reduce((s,v,i)=>s+v*y[i],0);
 const normalize=x=>{const sum=x.reduce((a,b)=>a+b,0);return x.map(v=>v/sum);};
 const scale=Math.max(...ids.map(i=>cov[i][i]));
 if(!ids.every(i=>cov[i].length===n&&cov[i].every(Number.isFinite)&&cov[i][i]>1e-20))
  throw Error("Each asset needs positive variance.");
 if(!ids.every(i=>ids.every(j=>Math.abs(cov[i][j]-cov[j][i])<=1e-12*scale)))
  throw Error("Asymmetric covariance estimate.");
 const c=cov.map(row=>row.map(v=>v/scale));
 // Reject singular estimates instead of silently switching objectives.
 const L=ids.map(()=>ids.map(()=>0));
 for(let i=0;i<n;i++)for(let j=0;j<=i;j++){
  const v=c[i][j]-dot(L[i],L[j]);
  if(i===j&&v<=1e-12)throw Error("Singular covariance estimate.");
  L[i][j]=i===j?Math.sqrt(v):v/L[j][j];
 }
 if(method==="Risk parity"){
  const x=ids.map(i=>1/Math.sqrt(c[i][i]));
  for(let step=0;step<1000;step++){
   for(const i of ids){
    const a=c[i][i],b=dot(c[i],x)-a*x[i],d=Math.hypot(b,2*Math.sqrt(a));
    x[i]=b>=0?2/(d+b):(d-b)/(2*a);
   }
   if(ids.every(i=>Math.abs(x[i]*dot(c[i],x)-1)<1e-10))return normalize(x);
  }
  throw Error("Risk contributions failed to converge.");
 }
 const sharpe=method==="Maximum Sharpe";
 let best=-Infinity,solution;
 for(let mask=1;mask<1<<n;mask++){
  const active=ids.filter(i=>mask&(1<<i));
  const matrix=active.map(i=>[...active.map(j=>c[i][j]),sharpe?means[i]:1]);
  for(let i=0;i<active.length;i++){
   const pivot=matrix[i][i];
   matrix[i]=matrix[i].map(v=>v/pivot);
   for(let j=0;j<active.length;j++)if(j!==i){
    const factor=matrix[j][i];
    matrix[j]=matrix[j].map((v,k)=>v-factor*matrix[i][k]);
   }
  }
  const raw=matrix.map(row=>active.length===1?1:row.at(-1));
  if(raw.some(v=>v<=0||!Number.isFinite(v)))continue;
  const sub=normalize(raw),w=ids.map(i=>sub[active.indexOf(i)]||0);
  const variance=dot(w,c.map(r=>dot(r,w)));
  const score=sharpe?dot(w,means)/Math.sqrt(variance):-variance;
  if(score>best){best=score;solution=w;}
 }
 if(!solution)throw Error("No feasible allocation.");
 return solution;
};
