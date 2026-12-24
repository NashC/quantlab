"use strict";
// Preserve training parameters and compare prior-close momentum against BIL.
globalThis.signalAlternatives=function(panel,menu,plan,winner){
 if(winner.rule!=="momentum")return [];
 return ["Absolute SPY","Dual momentum"].map(name=>{
  const orders={};
  try{
   for(const [fill,[signal,selected]] of Object.entries(plan.targets)){
    const i=panel.days.indexOf(fill),members=menu.targets.equal[fill][1];
    const score=k=>{
     if(!panel.columns[k]||!(members[k]>0))throw Error(k+" outside universe on "+fill);
     const value=signalMomentum(panel.columns[k],i,winner.lookback,winner.skip);
     if(!Number.isFinite(value))throw Error(k+" missing signal on "+signal);
     return value;
    };
    const hurdle=score("BIL"),weights={};
    for(const [k,w] of Object.entries(name==="Absolute SPY"?{SPY:1}:selected)){
     const key=score(k)>hurdle+1e-12?k:"BIL";
     weights[key]=(weights[key]||0)+w;
    }
    orders[fill]=[signal,weights];
   }
   return {name,orders:signalBillOrders(panel,menu,plan,orders)};
  }catch(e){return {name,reason:e.message};}
 });
};
