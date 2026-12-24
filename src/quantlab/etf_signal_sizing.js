"use strict";
globalThis.signalInverseWeights=function(panel,i,weights){
 const raw={};let sum=0;
 if(i<63)throw Error("Need 63 prior sessions.");
 for(const k of Object.keys(weights)){
  const vol=signalVolatility(panel.columns[k],i,63);
  if(!(vol>1e-12))throw Error("Missing or constant returns for "+k+" at "+panel.days[i]);
  raw[k]=1/vol;sum+=raw[k];
 }
 if(!(sum>0&&Number.isFinite(sum)))throw Error("Invalid inverse volatility allocation.");
 return Object.fromEntries(Object.entries(raw).map(([k,x])=>[k,x/sum]));
};
