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
 if(options.some(p=>![p.cagr,p.drawdown].every(Number.isFinite)||p.drawdown<0||p.drawdown>1))
  throw Error("Check the growth and drawdown values before comparing allocations.");
 const efficient=options.map(p=>!options.some(other=>dominates(other,p)));
 return items.map(item=>{
  // Prefer a non-dominated alternative, independent of how limits sort the table.
  const candidates=options.map((p,i)=>i).filter(i=>dominates(options[i],item.funded));
  candidates.sort((i,j)=>Number(efficient[j])-Number(efficient[i])||
   options[i].drawdown-options[j].drawdown||options[j].cagr-options[i].cagr);
  const index=candidates[0]??-1;
  return {...item,dominatedBy:index===-1?null:index===0?"Original holdings":
    items[index-1].name+" · "+items[index-1].weight+"%"};
 });
};
