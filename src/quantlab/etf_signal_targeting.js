"use strict";
// Realized volatility of the NEW weight vector on the preceding 63 sessions.
globalThis.signalVolTarget=function(panel,i,weights,target=.10){
 if(!Number.isFinite(target)||target<=0||target>1)throw Error("Invalid annual target.");
 if(i<63)throw Error("Need 63 prior sessions.");
 const values=Object.values(weights);
 if(values.some(w=>!Number.isFinite(w)||w<0)||Math.abs(values.reduce((a,b)=>a+b,0)-1)>1e-10)
  throw Error("Risk weights must be long-only and sum to one.");
 const history=new Array(63).fill(0);
 for(const [k,w] of Object.entries(weights)){
  for(let j=0;j<63;j++){
   const r=panel.columns[k][i-63+j];
   if(!Number.isFinite(r)||r<=-1)throw Error("Missing risk data for "+k+" at "+panel.days[i]);
   history[j]+=r*w;
  }
 }
 const vol=signalVolatility(history,63,63);
 if(!(vol>1e-12))throw Error("Insufficient variation at "+panel.days[i]);
 const scale=Math.min(1,target/vol);
 return {weights:Object.fromEntries(Object.entries(weights).map(([k,v])=>[k,v*scale])),cash:1-scale,vol};
};
