"use strict";
globalThis.signalMatched=function(folds){
 return ["Equal universe","SPY"].map((name,i)=>{
  const differences=[];
  for(const f of folds){
   const a=f.results?.[0]?.cagr,b=f.results?.[i+1]?.cagr;
   if(Number.isFinite(a)&&Number.isFinite(b))differences.push(Math.abs(a-b)<=1e-12?0:a-b);
  }
  differences.sort((a,b)=>a-b);
  const n=differences.length;
  return {name,matched:n,missing:folds.length-n,wins:differences.filter(x=>x>0).length,
   ties:differences.filter(x=>x===0).length,losses:differences.filter(x=>x<0).length,
   median:n?(differences[Math.floor((n-1)/2)]+differences[Math.floor(n/2)])/2:null,
   worst:differences[0]??null};
 });
};
