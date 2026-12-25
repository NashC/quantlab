"use strict";
globalThis.signalFamilyPlan=function(panel,menu,s){
 if(s.skip!==0||s.buffer!==0)throw Error("Guided search requires zero skip and buffer.");
 if(s.rule==="momentum"||s.rule==="volatility")return signalTargets(panel,menu,s);
 if(!["reversal","downside"].includes(s.rule)||s.skip!==0)throw Error("Unsupported strategy or skip.");
 // Rank ascending for prior losers and lower downside deviation.
 function score(values,i,n){
  if(s.rule==="reversal")return signalMomentum(values,i,n,0);
  let sum=0;
  for(let j=i-n;j<i;j++){
   const v=values[j];
   if(!Number.isFinite(v)||v<=-1)return null;
   sum+=Math.min(v,0)**2;
  }
  return Math.sqrt(252*sum/n);
 }
 return signalTargets(panel,menu,{...s,rule:"volatility"},undefined,score);
};
