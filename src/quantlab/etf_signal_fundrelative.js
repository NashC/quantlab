"use strict";
globalThis.signalFundRelative=function(panel,plan,share,accounts){
 const [selected,equal]=accounts;
 const chosen=signalFundProfit(panel,plan,share,selected);
 const passive={...plan,targets:plan.equal};
 const sample={days:panel.days.slice(plan.from,plan.to+1),columns:panel.columns,offset:plan.from};
 if(selected.fee_bp!==equal.fee_bp||selected.start!==equal.start||selected.end!==equal.end)
  throw Error("Mismatched passive terms.");
 const orders=signalFundOrders(plan.equal,sample.days[0],share),path=[];
 const net=replayTargets(sample,orders,"strict",equal.fee_bp,path);
 if(net.reason||["nav","fees","turnover","drawdown","cagr","volatility"].some(k=>
    !Number.isFinite(equal[k])||Math.abs(net[k]-equal[k])>1e-10))throw Error("Passive result differs.");
 const control={...equal,ledger:signalFundLedger(sample,orders,path,net,equal.fee_bp)};
 const rows=new Map();
 for(const [key,items] of [["selected",chosen],["equal",signalFundProfit(panel,passive,share,control)]]){
  for(const item of items){
   if(!rows.has(item.code))rows.set(item.code,{code:item.code,selected:0,equal:0});
   rows.get(item.code)[key]=item.net;
  }
 }
 const result=[...rows.values()].map(r=>({...r,change:r.selected-r.equal}));
 const sum=result.reduce((s,v)=>s+v.change,0);
 if(!Number.isFinite(sum)||Math.abs(sum-(selected.nav-equal.nav))>1e-9)throw Error("Relative contributions do not reconcile.");
 return result.sort((a,b)=>a.change-b.change||a.code.localeCompare(b.code));
};
