"use strict";
// BIL is a traded ETF. Merge reserve purchases with any existing BIL position.
globalThis.signalBillOrders=function(panel,menu,plan,orders){
 const c=panel.columns.BIL;
 if(!c)throw Error("No BIL history for this sample.");
 for(let i=plan.from;i<=plan.to;i++)
  if(!Number.isFinite(c[i])||c[i]<=-1)throw Error("Missing strict BIL return on "+panel.days[i]);
 const output={};
 for(const [fill,[signal,w]] of Object.entries(orders)){
  const eligible=menu.targets.equal[fill];
  if(!eligible||eligible[0]!==signal||!(eligible[1].BIL>0))throw Error("BIL outside universe on "+fill);
  const spare=1-Object.values(w).reduce((a,b)=>a+b,0);
  if(Object.values(w).some(x=>!Number.isFinite(x)||x<0)||!Number.isFinite(spare)||spare< -1e-12)throw Error("Invalid reserve weight.");
  const weights={...w};
  if(spare>1e-12)weights.BIL=(weights.BIL||0)+spare;
  output[fill]=[signal,weights];
 }
 return output;
};
