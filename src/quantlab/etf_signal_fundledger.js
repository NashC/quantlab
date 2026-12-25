"use strict";
globalThis.signalFundLedger=function(sample,orders,path,net,bp){
 const {days,columns,offset}=sample;
 let positions={},fees=0;
 const rows=[];
 for(let i=0;i<days.length;i++){
  const date=days[i];
  for(const k of Object.keys(positions))positions[k]*=1+columns[k][offset+i];
  if(!orders[date])continue;
  const [signal,target]=orders[date],next={};
  let buys=0,sells=0;
  for(const k of new Set([...Object.keys(positions),...Object.keys(target)])){
   const value=path[i]*(target[k]||0),delta=value-(positions[k]||0);
   if(value)next[k]=value;
   if(delta>0)buys+=delta;else sells-=delta;
  }
  const fee=(buys+sells)*bp/10000;
  if(Math.abs(buys+fee-sells-(i?0:1))>1e-9)throw Error("Trade cash does not balance on "+date);
  rows.push({signal,date,buys,sells,fee,nav:path[i]});positions=next;fees+=fee;
 }
 if(Math.abs(fees-net.fees)>1e-9)throw Error("Ledger fees do not reconcile.");
 return rows;
};
