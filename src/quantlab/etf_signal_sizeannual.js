"use strict";
globalThis.signalSizeAnnual=function(days,path,equalPath,spyPath){
 const selected=signalFundYears(days,path);
 const equal=equalPath&&signalFundYears(days,equalPath);
 const spy=spyPath&&signalFundYears(days,spyPath);
 return selected.map((v,i)=>({year:v.year,selected:v.change,equal:equal?.[i].change,spy:spy?.[i].change}));
};
