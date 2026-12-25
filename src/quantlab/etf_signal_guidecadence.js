"use strict";
globalThis.signalGuideCadence=function(panel,menu,r,bp){
 return ["monthly","quarterly"].map(frequency=>{
  try{
   const plan=signalFamilyPlan(panel,menu,{...r.winner,start:r.test,end:r.end,frequency});
   const [selected,equal,spy]=compareSignals(panel,plan,"strict",bp);
   return {frequency,fills:plan.decisions.length,selected,equal,spy};
  }catch(e){return {frequency,reason:e.message};}
 });
};
