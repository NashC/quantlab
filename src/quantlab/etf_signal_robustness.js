"use strict";
globalThis.signalRiskTests=function(panel,plan,ranking,fold,valuation,bp){
 if(fold.results[0].reason)return [];
 const sample={days:panel.days.slice(plan.from,plan.to+1),columns:panel.columns,offset:plan.from};
 const costs=[...new Set([bp,0,Math.min(bp+10,100),Math.min(bp+25,100)])];
 const base=new Map();
 for(const cost of costs){
  try{base.set(cost,replayTargets(sample,plan.targets,valuation,cost));}
  catch(e){base.set(cost,{reason:"Baseline: "+e.message});}
 }
 const grid=signalCorrelationGrid(panel,plan,ranking,fold);
 const standard=grid.find(x=>x.sessions===63&&x.limit===.8);
 function build(name,input,inverse,target){
  if(input.reason)return {name,reason:input.reason};
  const orders={},forecasts={};let reserve=0;
  try{
   for(const [fill,[signal,w]] of Object.entries(input.orders)){
    const i=panel.days.indexOf(fill);
    const sized=inverse?signalInverseWeights(panel,i,w):w;
    const risk=target?signalVolTarget(panel,i,sized):{weights:sized,cash:0};
    orders[fill]=[signal,risk.weights];
    if(target)forecasts[fill]={vol:risk.vol,cash:risk.cash};
    reserve+=risk.cash;
   }
   return {name,orders,forecasts,meanCash:reserve/Object.keys(orders).length};
  }catch(e){return {name,reason:e.message};}
 }
 const original={orders:plan.targets};
 const cases=[...grid,build("Inverse volatility",original,true,false),
  build("10% target",original,false,true),build("Correlation + inverse + target",standard,true,true)];
 return cases.flatMap(row=>(row.sessions?[bp]:costs).map(cost=>{
  const result={name:row.name,bp:cost,meanCash:row.meanCash??0};
  if(row.reason)return {name:row.name,bp:cost,reason:row.reason};
  result.maxWeight=Math.max(...Object.values(row.orders).map(([,w])=>Math.max(...Object.values(w))));
  result.scaled=row.forecasts?Object.values(row.forecasts).filter(f=>f.cash>1e-12).length:0;
  result.fills=Object.keys(row.orders).length;
  const control=base.get(cost);
  if(control.reason)return {...result,reason:control.reason};
  try{
   const net=replayTargets(sample,row.orders,valuation,cost,undefined,!!row.forecasts);
   if(net.reason)return {...result,reason:net.reason};
   return {...result,net,control,edge:net.cagr-control.cagr,relief:control.drawdown-net.drawdown,
    ...(cost===bp?{orders:row.orders,forecasts:row.forecasts}:{})};
  }catch(e){return {...result,reason:e.message};}
 }));
};
