"use strict";
globalThis.signalFundLedger=function(sample,orders,path,net,bp){
 const {days,columns,offset}=sample;
 if(path.length!==days.length||path.some(v=>!Number.isFinite(v)||v<=0)||
    !Number.isFinite(net.nav)||Math.abs(net.nav-path.at(-1))>1e-9)
  throw Error("Invalid ledger path.");
 let positions={},fees=0,volume=0;
 const rows=[];
 for(let i=0;i<days.length;i++){
  const date=days[i];
  for(const k of Object.keys(positions))positions[k]*=1+columns[k][offset+i];
  const before=i?Object.values(positions).reduce((a,b)=>a+b,0):1;
  if(!Number.isFinite(before)||before<=0)throw Error("Invalid ledger marks.");
  if(!orders[date]){
   if(Math.abs(path[i]-before)>1e-9)throw Error("Ledger value differs on "+date);
   continue;
  }
  const [signal,target]=orders[date],next={};
  let buys=0,sells=0;
  for(const k of new Set([...Object.keys(positions),...Object.keys(target)])){
   const value=path[i]*(target[k]||0),delta=value-(positions[k]||0);
   if(value)next[k]=value;
   if(delta>0)buys+=delta;else sells-=delta;
  }
  const fee=(buys+sells)*bp/10000;
  if(Math.abs(buys+fee-sells-(i?0:1))>1e-9)throw Error("Trade cash does not balance on "+date);
  if(i)volume+=(buys+sells)/before;
  rows.push({signal,date,buys,sells,fee,nav:path[i]});positions=next;fees+=fee;
 }
 const years=(Date.parse(days.at(-1))-Date.parse(days[0]))/31557600000;
 if(rows.length!==Object.keys(orders).length||!Number.isFinite(net.turnover)||
    Math.abs(volume/(2*years)-net.turnover)>1e-9)throw Error("Ledger turnover does not reconcile.");
 if(!Number.isFinite(net.fees)||Math.abs(fees-net.fees)>1e-9)throw Error("Ledger fees do not reconcile.");
 return rows;
};
