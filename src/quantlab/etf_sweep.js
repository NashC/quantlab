"use strict";
globalThis.sweepAllocations=function(items,snapshot,weights){
 if(!Array.isArray(weights)||!weights.length||weights.length>10||
    weights.some(x=>!Number.isInteger(x)||x<=0||x>100)||new Set(weights).size!==weights.length)
  throw Error("Choose up to ten distinct whole percentages from 1 to 100.");
 return items.flatMap(({name,input,passive,benchmark})=>weights.map(weight=>{
  let paths;
  const {baseline,funded,overlap,correlation}=estimateImpact(snapshot,input,weight/100,v=>{paths=v;});
  return {name,weight,baseline,funded,paths,overlap,correlation,passive,benchmark,start:input.days[0],entry:input.entry};
 }));
};
