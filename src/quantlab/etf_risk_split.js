"use strict";
globalThis.riskSplit=function(item){
 const {holdingsRisk:h,strategyRisk:s,volatility:v}=item.funded;
 if(![h,s,v].every(Number.isFinite))return null;
 if(Math.abs(h+s-v)>1e-9)throw Error("Risk components do not reconcile.");
 return {holdings:h,strategy:s,total:v,correlation:item.correlation,overlap:item.overlap};
};
