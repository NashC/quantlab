"use strict";
globalThis.signalTradeRows=function(history){
 const rows=[],ledger=history.accounts[0].ledger;
 let previous=new Map(),index=0;
 for(const s of history.sessions){
  const end=new Map(s.holdings.map(h=>[h.code,h.value]));
  if(s.day===s.lastFill){
   const tx=ledger[index++];
   if(!tx||![tx.buys,tx.sells,tx.fee].every(Number.isFinite)||!(tx.signal<s.day))
    throw Error("Invalid trade ledger entry.");
   let buys=0,sales=0,fees=0;
   for(const [code,flow] of s.flows){
    const before=(previous.get(code)||0)+flow.gain,after=end.get(code)||0;
    const delta=after-before;
    const rate=history.accounts[0].fee_bp/10000;
    if(![delta,flow.fee,rate].every(Number.isFinite)||Math.abs(Math.abs(delta)*rate-flow.fee)>1e-12)
     throw Error("Invalid ETF trade fee.");
    if(delta===0)continue;
    if(delta>0)buys+=delta;else sales-=delta;
    fees+=flow.fee;
    rows.push({signal:tx.signal,fill:s.day,code,before,after,delta,fee:flow.fee});
   }
   if(tx.date!==s.day||Math.max(Math.abs(buys-tx.buys),Math.abs(sales-tx.sells),Math.abs(fees-tx.fee))>1e-9)
    throw Error("ETF orders do not match the ledger.");
  }
  previous=end;
 }
 if(index!==ledger.length)throw Error("Unmatched ledger dates.");
 return rows;
};
globalThis.signalTradeCSV=function(rows,id){
 if(!/^[a-f0-9]{64}$/.test(id))throw Error("Invalid allocation ID.");
 const lines=["allocation_id,signal_date,fill_date,ETF,before_usd,after_usd,signed_trade_usd,fee_usd"];
 for(const t of rows){
  if(!/^[A-Z0-9][A-Z0-9._-]*$/.test(t.code))throw Error("Unsupported ticker in trade export.");
  if(![t.signal,t.fill].every(d=>/^\d{4}-\d{2}-\d{2}$/.test(d))||t.signal>=t.fill||
     ![t.before,t.after,t.delta,t.fee].every(Number.isFinite))throw Error("Invalid trade export.");
  lines.push([id,t.signal,t.fill,t.code,...[t.before,t.after,t.delta,t.fee].map(x=>(10000*x).toFixed(10))].join(","));
 }
 return lines.join("\r\n")+"\r\n";
};
