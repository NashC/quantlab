"use strict";
globalThis.signalEstimate=function(panel,codes,i,sessions,shrink){
 if(!Number.isInteger(i)||!Number.isInteger(sessions)||i<sessions||sessions<2||!Number.isFinite(shrink)||shrink<0||shrink>1)throw Error("Insufficient risk history.");
 const x=codes.map(k=>{
  const values=panel.columns[k]?.slice(i-sessions,i);
  if(values?.length!==sessions||!values.every(v=>Number.isFinite(v)&&v> -1))throw Error("Incomplete prior returns for "+k+" at "+panel.days[i]);
  return values;
 });
 const means=x.map(row=>row.reduce((a,b)=>a+b,0)/sessions);
 const centered=x.map((row,j)=>row.map(v=>v-means[j]));
 const cov=centered.map((a,j)=>centered.map((b,k)=>a.reduce((s,v,t)=>s+v*b[t],0)/(sessions-1)*(j===k?1:1-shrink)));
 return {means,cov};
};
globalThis.signalAllocationShift=function(base,other){
 const dates=Object.keys(base);
 if(!dates.length||dates.length!==Object.keys(other).length||dates.some(d=>!other[d]))return null;
 const changes=dates.map(d=>{
  const a=base[d][1],b=other[d][1];
  return [...new Set([...Object.keys(a),...Object.keys(b)])].reduce((s,k)=>s+Math.abs((a[k]||0)-(b[k]||0)),0)/2;
 });
 return {mean:changes.reduce((a,b)=>a+b,0)/changes.length,max:Math.max(...changes)};
};
