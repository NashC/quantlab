"use strict";
globalThis.signalResilience=function(panel,menu,run,settings,share,window){
 const {bp,valuation}=run;
 const stressed=Math.min(100,bp+10);
 const looks=[settings.lookback,...[settings.lookback-21,settings.lookback+21].filter(n=>n>=2&&n<=252&&n>run.settings.skip)];
 const cases=[];
 for(const lookback of looks){
  try{
   const plan=signalWeightedPlan(panel,menu,{...settings,lookback},share,window);
   const sample={days:panel.days.slice(plan.from,plan.to+1),columns:panel.columns,offset:plan.from};
   const orders={[settings.start]:[plan.targets[settings.start][0],{SPY:1}]};
   for(const cost of new Set([bp,stressed])){
    const net=replayTargets(sample,plan.targets,valuation,cost);
    const spy=replayTargets(sample,orders,valuation,cost);
    const reason=net.reason||spy.reason;
    cases.push({lookback,cost,net,reason,edge:reason?null:net.cagr-spy.cagr});
   }
  }catch(e){cases.push({lookback,reason:e.message});}
 }
 const reason=cases.find(c=>c.reason)?.reason||(looks.length<2?"No neighboring lookback":bp===100?"Already at cost ceiling":null);
 return {settings,share,window,cases,net:cases[0].net,reason,
  floor:reason?null:Math.min(...cases.map(c=>c.edge))};
};
