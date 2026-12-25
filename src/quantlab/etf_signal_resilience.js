"use strict";
globalThis.signalResilience=function(panel,menu,run,settings,share,window){
 const {bp,valuation}=run;
 const stressed=Math.min(100,bp+10);
 const looks=[settings.lookback,...[settings.lookback-21,settings.lookback+21].filter(n=>n>=2&&n<=252&&n>run.settings.skip)];
 const cases=[],costs=[...new Set([bp,stressed])];
 for(const lookback of looks){
  try{
   const plan=signalWeightedPlan(panel,menu,{...settings,lookback},share,window);
   const sample={days:panel.days.slice(plan.from,plan.to+1),columns:panel.columns,offset:plan.from};
   const orders={[settings.start]:[plan.targets[settings.start][0],{SPY:1}]};
   for(const cost of costs)try{
    const net=replayTargets(sample,plan.targets,valuation,cost);
    const spy=replayTargets(sample,orders,valuation,cost);
    const reason=net.reason||spy.reason||(!Number.isFinite(net.cagr-spy.cagr)?'Invalid return difference':null);
    cases.push({lookback,cost,net,reason,edge:reason?null:net.cagr-spy.cagr});
   }catch(e){cases.push({lookback,cost,reason:e.message});}
  }catch(e){for(const cost of costs)cases.push({lookback,cost,reason:e.message});}
 }
 const failed=cases.find(c=>c.reason);
 const reason=(failed&&failed.lookback+' sessions at '+failed.cost+' bp · '+failed.reason)||(looks.length<2?"No neighboring lookback":bp===100?"Already at cost ceiling":null);
 const worst=reason?null:cases.reduce((a,b)=>a.edge<=b.edge?a:b);
 return {settings,share,window,cases,net:cases[0].net,reason,
  worst:worst?{lookback:worst.lookback,cost:worst.cost}:null,
  floor:reason?null:Math.min(...cases.map(c=>c.edge))};
};
