"use strict";
// Center and normalize the 63 strict returns immediately before the fill.
globalThis.signalCorrelationFilter=function(panel,index){
 const cache=new Map();
 function vector(k){
  if(cache.has(k))return cache.get(k);
  if(index<63)return null;
  const x=panel.columns[k].slice(index-63,index);
  if(x.length!==63||!x.every(r=>Number.isFinite(r)&&r> -1))return null;
  const mean=x.reduce((a,b)=>a+b,0)/63;
  const dev=x.map(v=>v-mean),norm=Math.hypot(...dev);
  if(norm<=1e-14)return null;
  const unit=dev.map(v=>v/norm);
  cache.set(k,unit);return unit;
 }
 return (code,selected)=>{
  const a=vector(code);
  if(!a)return false;
  return selected.every(k=>{
   const b=vector(k);
   return b&&a.reduce((sum,x,i)=>sum+x*b[i],0)<=.8+1e-12;
  });
 };
};
