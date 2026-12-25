"use strict";
globalThis.signalGuideSnapshot=function(config,r,model,check){
 const {cagr,drawdown,turnover,volatility,nav}=r.results[0];
 return {model,check,sessions:r.days.join(','),data:signalDataHash,universe:config.key,frequency:config.frequency,fee_bp:config.bp,
  start:r.test,end:r.end,train:r.start,cut:r.cut,valuation:"strict",cagr,drawdown,turnover,volatility,nav};
};
globalThis.signalGuideDifferences=function(a,b){
 return ["data","universe","frequency","fee_bp","start","end","train","cut","valuation","sessions"].filter(k=>a[k]!==b[k]);
};
