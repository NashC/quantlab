"use strict";
globalThis.menuStudies??={};
menuStudies.fees={
 title:"Trading cost sensitivity",
 headers:["Model","5 bp CAGR","15 bp CAGR","15 minus 5 (bp)","5 bp turnover","15 bp turnover","Status"],
 render({group,find,put,label,pct,loss,delta,model,fee}){
 for(const r of group){
  const low=find(r.model,"5"),high=find(r.model,"15");
  put(label(r.model),pct(low.cagr),pct(high.cagr),delta(high.cagr,low.cagr,10000),pct(low.turnover),pct(high.turnover),low.reason||high.reason||"Available");
 }
 return "Both cost assumptions apply to buys and sells, including initial deployment. The selected valuation is held fixed. Positive changes mean higher CAGR at 15 bp.";
 }
};
