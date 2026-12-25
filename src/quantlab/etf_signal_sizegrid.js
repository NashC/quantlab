"use strict";
globalThis.signalSizeGrid=async function(panel,plan,bp,pause,menu,search){
 const sample=signalValidateFundPlan(panel,plan),{days}=sample,rows=[];
 const cadence=search?signalSizeCadence(panel,menu,search):null;
 const delay=signalSizeDelay(panel,plan),entry=signalSizeDelay(panel,plan,true);
 const spyPath=[],spyOrders=signalFundOrders(plan.targets,days[0],0);
 const spy=replayTargets(sample,spyOrders,"strict",bp,spyPath);
 for(let step=0;step<=20;step++){
  await pause(step);
  const share=step/20,orders=signalFundOrders(plan.targets,days[0],share);
  const passive=signalFundOrders(plan.equal,days[0],share),path=[];
  const net=replayTargets(sample,orders,"strict",bp,path);
  const equalPath=[],equal=replayTargets(sample,passive,"strict",bp,equalPath);
  const timing=share?delay:entry;
  const delayed=timing.reason?timing:signalSizePair(timing.sample,timing.targets,timing.equal,share,bp);
  const alternate=!share&&cadence?{frequency:cadence.frequency,...signalSizePair(sample,plan.targets,plan.equal,0,bp)}:
   cadence&&!cadence.reason?{frequency:cadence.frequency,
   ...signalSizePair(cadence.sample,cadence.alternate.targets,cadence.alternate.equal,share,bp)}:cadence;
  if(net.reason){rows.push({share,net,equal,delayed,alternate});continue;}
  const annual=signalSizeAnnual(days,path,equal.reason?null:equalPath,spy.reason?null:spyPath);
  const exposure=signalFundExposure(orders);
  const capture=spy.reason?null:signalSizeCapture(days,path,spyPath);
  const stressed=signalSizeStress(sample,orders,passive,bp,net,equal);
  rows.push({share,net,equal,spyBlock:spy.reason,annual,delayed,alternate,largest:exposure.max.value,code:exposure.tied.join(", "),peak:exposure.max.date,capture,stressed});
 }
 return {rows,spy};
};
