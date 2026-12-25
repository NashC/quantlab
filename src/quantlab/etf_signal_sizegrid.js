"use strict";
globalThis.signalSizeGrid=async function(panel,plan,bp,pause){
 const days=panel.days.slice(plan.from,plan.to+1);
 const sample={days,columns:panel.columns,offset:plan.from},rows=[];
 const spyPath=[],spyOrders=signalFundOrders(plan.targets,days[0],0);
 const spy=replayTargets(sample,spyOrders,"strict",bp,spyPath);
 for(let step=0;step<=20;step++){
  await pause(step);
  const share=step/20,orders=signalFundOrders(plan.targets,days[0],share);
  const passive=signalFundOrders(plan.equal,days[0],share),path=[];
  const net=replayTargets(sample,orders,"strict",bp,path);
  const equal=replayTargets(sample,passive,"strict",bp);
  if(net.reason){rows.push({share,net,equal});continue;}
  const exposure=signalFundExposure(orders);
  const capture=spy.reason?null:signalSizeCapture(days,path,spyPath);
  const stressed=signalSizeStress(sample,orders,passive,bp,net,equal);
  rows.push({share,net,equal,largest:exposure.max.value,code:exposure.max.code,capture,stressed});
 }
 return {rows,spy};
};
