"use strict";
// Flag close scores only across a selected/excluded boundary, including retention.
globalThis.signalTies=function(scored,weights){
 const pairs=[];
 for(let i=1;i<scored.length;i++){
  const a=scored[i-1],b=scored[i],gap=Math.abs(a.score-b.score);
  const held=Object.hasOwn(weights,a.code);
  if(gap<=1e-12&&held!==Object.hasOwn(weights,b.code))
   pairs.push({included:held?a.code:b.code,excluded:held?b.code:a.code,gap});
 }
 return pairs;
};
