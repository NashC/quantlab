"use strict";
globalThis.signalFundControl=function(panel,plan,share,bp){
 const days=panel.days.slice(plan.from,plan.to+1);
 const sample={days,columns:panel.columns,offset:plan.from};
 const accounts=[];
 for(const [model,targets,fraction] of [["Selected",plan.targets,share],["Equal universe",plan.equal,share],["SPY",plan.targets,0]]){
  const orders=signalFundOrders(targets,days[0],fraction);
  const path=[],net=replayTargets(sample,orders,"strict",bp,path);
  const ledger=model==="Selected"&&!net.reason?signalFundLedger(sample,orders,path,net,bp):null;
  accounts.push({model,start:days[0],end:days.at(-1),fee_bp:bp,...net,ledger});
 }
 return accounts;
};
