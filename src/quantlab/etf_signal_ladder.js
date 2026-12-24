"use strict";
globalThis.signalTargetLadder=function(panel,menu,plan,fold,valuation,bp){
 if(fold.results[0].reason)return [];
 const sample={days:panel.days.slice(plan.from,plan.to+1),columns:panel.columns,offset:plan.from};
 const inputs=signalControlOrders(panel,plan,fold),rows=[];
 function replay(orders,reserve){
  const path=[];
  const targets=reserve==="BIL"?signalBillOrders(panel,menu,plan,orders):orders;
  const net=replayTargets(sample,targets,valuation,bp,path,reserve!=="BIL");
  if(net.reason)throw Error(net.reason);
  return {...net,...signalRatios(path,net.cagr)};
 }
 for(const target of [.08,.10,.12,.15]){
  const controls=new Map();
  for(const input of inputs){
   const orders={};let reason=input.reason,cash=0;
   if(!reason)try{
    for(const [fill,[signal,w]] of Object.entries(input.orders)){
     const sized=signalVolTarget(panel,panel.days.indexOf(fill),w,target);
     orders[fill]=[signal,sized.weights];cash+=sized.cash;
    }
   }catch(e){reason=e.message;}
   for(const reserve of ["Idle","BIL"]){
    const row={target,reserve,name:input.name};
    rows.push(row);
    if(reason){row.reason=reason;continue;}
    try{
     row.net=replay(orders,reserve);row.meanReserve=cash/Object.keys(orders).length;
    }catch(e){row.reason=e.message;continue;}
    row.totalReserve=row.meanReserve+(reserve==="BIL"?Object.values(orders).reduce((sum,[,w])=>sum+(w.BIL||0),0)/Object.keys(orders).length:0);
    if(input.name==="SPY target"){controls.set(reserve,row.net);continue;}
    const spy=controls.get(reserve);
    row.targetEdge=spy?row.net.cagr-spy.cagr:null;
    row.volGap=spy?row.net.volatility-spy.volatility:null;
    try{
     row.exposureSpy=replay(signalExposureSpy(orders,reserve),reserve);
     row.exposureEdge=row.net.cagr-row.exposureSpy.cagr;
    }catch(e){row.exposureReason=e.message;}
   }
  }
 }
 return rows;
};
