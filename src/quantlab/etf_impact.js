"use strict";
// Only public experiment inputs cross the loopback connection. Imported
// positions, the blend and its diagnostics live in the browser tab.
globalThis.estimateImpact=function(snapshot, data, allocation){
 if(!Number.isFinite(allocation)||allocation<0||allocation>1)throw Error("Choose an allocation from 0 to 100%.");
 const {days,symbols,fee_bp,entry,strategy,charges,turnover,initial}=data;
 const n=days.length;
 const positions=Object.entries(snapshot.weights);
 const missing=positions.filter(([k])=>k!=="CASH"&&!symbols.includes(k));
 if(missing.length)throw Error("No matching history in the selected experiment for "+missing.map(([s])=>s).join(", ")+". No positions were dropped.");
 if(positions.some(([,w])=>!Number.isFinite(w)||w<0)||Math.abs(positions.reduce((s,[,w])=>s+w,0)-1)>1e-8)
  throw Error("Invalid holdings weights.");
 const rate=fee_bp/10000, cash=snapshot.weights.CASH??0;
 const entryValue=10000/(1+(1-cash)*rate);
 const original=new Array(n).fill(10000);
 original.fill(entryValue*cash,entry);
 for(const [symbol,w] of positions){
  if(symbol==="CASH")continue;
  const encoded=data.columns[symbols.indexOf(symbol)];
  const bytes=Uint8Array.from(atob(encoded),c=>c.charCodeAt(0));
  const v=new DataView(bytes.buffer);
  if(bytes.length!==(n-entry-1)*8)throw Error("Incomplete holding history.");
  let value=entryValue*w;
  original[entry]+=value;
  for(let i=entry+1;i<n;i++){
   value*=1+v.getFloat64((i-entry-1)*8,true);
   original[i]+=value;
  }
 }
 const daysElapsed=(Date.parse(days.at(-1))-Date.parse(days[0]))/86400000;
 function summary(x){
  const path=original.map((v,i)=>(1-x)*v+x*strategy[i]);
  let peak=10000,dd=0;
  for(const v of path){
   if(!Number.isFinite(v)||v<=0)throw Error("Invalid net path.");
   peak=Math.max(peak,v);dd=Math.max(dd,1-v/peak);
  }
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
  return {end:path.at(-1),cagr:(path.at(-1)/10000)**(365.25/daysElapsed)-1,drawdown:dd,
   largest:Math.max(0,...risky),cost:(1-x)*(10000-entryValue)+x*charges,turnover:traded};
 }
 return {baseline:summary(0),funded:summary(allocation)};
};
