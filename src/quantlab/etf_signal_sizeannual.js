"use strict";
globalThis.signalSizeAnnual=function(days,path,equalPath,spyPath){
 const selected=signalFundYears(days,path);
 const equal=equalPath&&signalFundYears(days,equalPath);
 const spy=spyPath&&signalFundYears(days,spyPath);
 for(const [parts,values] of [[selected,path],[equal,equalPath],[spy,spyPath]]){
  if(!parts)continue;
  const end=parts.reduce((a,v)=>a*(1+v.change),1);
  if(!Number.isFinite(end)||Math.abs(end-values.at(-1))>1e-9)throw Error("Annual returns do not reconcile.");
 }
 return selected.map((v,i)=>({year:v.year,first:v.first,last:v.last,selected:v.change,equal:equal?.[i].change,spy:spy?.[i].change}));
};
