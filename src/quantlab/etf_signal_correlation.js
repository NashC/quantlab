"use strict";
// Center and normalize the strict returns immediately before the fill.
globalThis.signalCorrelationFilter=function(panel,index,sessions=63,limit=.8){
 if(!Number.isInteger(sessions)||sessions<2||!Number.isFinite(limit)||limit< -1||limit>1)
  throw Error("Invalid correlation settings.");
 const cache=new Map();
 function vector(k){
  if(cache.has(k))return cache.get(k);
  if(index<sessions)return null;
  const x=panel.columns[k].slice(index-sessions,index);
  if(x.length!==sessions||!x.every(r=>Number.isFinite(r)&&r> -1))return null;
  const mean=x.reduce((a,b)=>a+b,0)/sessions;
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
   return b&&a.reduce((sum,x,i)=>sum+x*b[i],0)<=limit+1e-12;
  });
 };
};
