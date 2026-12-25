"use strict";
globalThis.signalFundProfit=function(panel,plan,share,account){
 const orders=signalFundOrders(plan.targets,panel.days[plan.from],share);
 const rows=new Map(),holdings=new Map();
 let n=0;
 for(let i=plan.from;i<=plan.to;i++){
  for(const [code,value] of holdings){
   const pnl=value*panel.columns[code][i];
   rows.get(code).gross+=pnl;holdings.set(code,value+pnl);
  }
  const date=panel.days[i];
  if(!orders[date])continue;
  const tx=account.ledger[n++],weights=orders[date][1];
  if(!tx||tx.date!==date||tx.signal!==orders[date][0]||!Number.isFinite(tx.nav))throw Error("Unexpected trade date.");
  for(const code of new Set([...holdings.keys(),...Object.keys(weights)])){
   const value=(weights[code]||0)*tx.nav;
   if(!rows.has(code))rows.set(code,{code,gross:0,fees:0});
   rows.get(code).fees+=Math.abs(value-(holdings.get(code)||0))*account.fee_bp/10000;
   if(value)holdings.set(code,value);else holdings.delete(code);
  }
 }
 const result=[...rows.values()].map(r=>({...r,net:r.gross-r.fees}));
 const total=result.reduce((v,r)=>v+r.net,0);
 const paid=result.reduce((v,r)=>v+r.fees,0);
 if(n!==account.ledger.length||!Number.isFinite(account.fees)||Math.abs(paid-account.fees)>1e-9)
  throw Error("ETF fees do not reconcile.");
 if(!Number.isFinite(account.nav)||!Number.isFinite(total)||Math.abs(total+1-account.nav)>1e-9)throw Error("ETF contributions do not reconcile.");
 return result.sort((a,b)=>a.net-b.net);
};
