"use strict";
globalThis.riskSplit=function(item){
 const {holdingsRisk:h,strategyRisk:s,volatility:v}=item.funded;
 if(![h,s,v].every(Number.isFinite))return null;
 if(v<0||item.correlation!=null&&(!Number.isFinite(item.correlation)||Math.abs(item.correlation)>1)||
    item.overlap!=null&&(!Number.isFinite(item.overlap)||item.overlap<0||item.overlap>1+1e-12))
  throw Error("Invalid portfolio risk or overlap.");
 if(Math.abs(h+s-v)>1e-9)throw Error("Risk components do not reconcile.");
 return {holdings:h,strategy:s,total:v,correlation:item.correlation,overlap:item.overlap};
};
