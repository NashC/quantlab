"use strict";
// Include the option of keeping the original holdings unchanged.
globalThis.allocationFrontier=function(items){
 if(!items.length)return [];
 const original=items[0].baseline,options=[original,...items.map(r=>r.funded)];
 const eps=1e-12;
 function dominates(a,b){
  return a.cagr>=b.cagr-eps&&a.drawdown<=b.drawdown+eps&&
   (a.cagr>b.cagr+eps||a.drawdown<b.drawdown-eps);
 }
 return items.map(item=>{
  const index=options.findIndex(p=>dominates(p,item.funded));
  return {...item,dominatedBy:index===-1?null:index===0?"Original holdings":
    items[index-1].name+" · "+items[index-1].weight+"%"};
 });
};
