"use strict";
globalThis.signalEvidence=function(rows){
 if(!Array.isArray(rows)||rows.length>10000)throw Error("Use an array of up to 10,000 snapshots.");
 const data=new Map();
 for(const r of rows){
  const date=d=>typeof d==="string"&&/^\d{4}-\d\d-\d\d$/.test(d)&&Number.isFinite(Date.parse(d))&&new Date(d).toISOString().startsWith(d);
  if(!r||!date(r.signal)||!date(r.available)||r.available>r.signal||r.signal>"2020-12-31"||
     typeof r.source!=="string"||!r.source.trim()||typeof r.code!=="string"||!/^[A-Z0-9.-]{1,20}$/.test(r.code)||
     (r.multiple==null&&r.holdings==null)||r.multiple!=null&&(!Number.isFinite(r.multiple)||!r.multiple))
   throw Error("Check signal date, availability, source, fund and signed target.");
  if(r.holdings!=null){
   const h=r.holdings,v=Object.values(h);
   if(typeof h!=="object"||Array.isArray(h)||Object.keys(h).some(k=>!k.trim()||k.trim()!==k)||
      v.some(x=>!Number.isFinite(x)||x<0)||Math.abs(v.reduce((a,b)=>a+b,0)-1)>1e-8)
    throw Error("Each long-only holdings map must sum to one.");
  }
  if(!data.has(r.signal))data.set(r.signal,new Map());
  const day=data.get(r.signal);
  if(day.has(r.code))throw Error("Duplicate snapshot.");
  day.set(r.code,r);
 }
 return data;
};
globalThis.signalOverlap=function(weights,evidence){
 const codes=Object.keys(weights),pairs=[];
 for(const [i,a] of codes.entries()){
  const x=evidence.get(a)?.holdings;
  if(!x)continue;
  for(const b of codes.slice(i+1)){
   const y=evidence.get(b)?.holdings;
   if(!y)continue;
   let shared=0;
   for(const [key,w] of Object.entries(x))if(Object.hasOwn(y,key))shared+=Math.min(w,y[key]);
   pairs.push({a,b,shared:Math.min(1,shared)});
  }
 }
 return {possible:codes.length*(codes.length-1)/2,matched:pairs.length,
  mean:pairs.length?pairs.reduce((sum,p)=>sum+p.shared,0)/pairs.length:null,
  highest:pairs.sort((a,b)=>b.shared-a.shared)[0]??null};
};
