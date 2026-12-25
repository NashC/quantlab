"use strict";
// Preserve training parameters and compare prior-close momentum against BIL.
globalThis.signalAlternatives=function(panel,menu,plan,winner){
 if(winner.rule!=="momentum")return [];
 return ["Absolute SPY","Dual momentum"].map(name=>{
  const orders={};let switches=0;
  try{
   for(const [fill,[signal,selected]] of Object.entries(plan.targets)){
    const i=panel.days.indexOf(fill),[date,members]=menu.targets.equal[fill]||[];
    if(i<1||signal!==panel.days[i-1]||date!==signal||!members)throw Error("Unmatched signal on "+fill);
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
    if((weights.BIL||0)>(name==="Absolute SPY"?0:selected.BIL||0)+1e-12)switches++;
    orders[fill]=[signal,weights];
   }
   return {name,switches,fills:Object.keys(orders).length,orders:signalBillOrders(panel,menu,plan,orders)};
  }catch(e){return {name,reason:e.message};}
 });
};
