"use strict";
globalThis.signalFundRelative=function(panel,plan,share,accounts){
 const [selected,equal]=accounts;
 const chosen=signalFundProfit(panel,plan,share,selected);
 const passive={...plan,targets:plan.equal};
 const control=signalFundControl(panel,passive,share,equal.fee_bp)[0];
 if(control.reason||Math.abs(control.nav-equal.nav)>1e-10)throw Error("Passive result differs.");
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
