"use strict";
globalThis.inspectTargets=function(menu,model,fill,put,pct){
 const history=menu.targets[model];
 const dates=Object.keys(history).filter(day=>day<=fill).sort();
 if(!dates.length)return "No earlier target.";
 const day=dates.at(-1),[signal,weights]=history[day];
 const prior=day===fill?(history[dates.at(-2)]?.[1]||{}):weights;
 const symbols=[...new Set([...Object.keys(weights),...Object.keys(prior)])];
 symbols.sort((a,b)=>(weights[b]||0)-(weights[a]||0)||a.localeCompare(b));
 for(const code of symbols){
  const w=weights[code]||0,p=prior[code]||0;
  put(code,pct(w),day===fill?pct(p):"—",day===fill?((w-p)*100).toFixed(2)+" pp":"No trade");
 }
 return (day===fill?"Scheduled target":"Carried target · no new order")+" · Signal "+signal+" · Fill "+day+" · "+Object.keys(weights).length+" positions. Targets exclude intervening drift and may differ from current holdings.";
};
