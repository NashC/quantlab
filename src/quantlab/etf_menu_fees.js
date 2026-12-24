"use strict";
globalThis.menuStudies??={};
menuStudies.fees={
 title:"Trading cost sensitivity",
 headers:["Model","5 bp CAGR","15 bp CAGR","15 minus 5 (bp)","5 bp turnover","15 bp turnover","Status","5 bp drawdown","15 bp drawdown","Drawdown reduction (pp)"],
 render({group,find,put,label,pct,loss,delta,model,fee}){
 for(const r of group){
  const low=find(r.model,"5"),high=find(r.model,"15");
  put(label(r.model),pct(low.cagr),pct(high.cagr),delta(high.cagr,low.cagr,10000),pct(low.turnover),pct(high.turnover),low.reason||high.reason||"Available",loss(low.drawdown),loss(high.drawdown),delta(low.drawdown,high.drawdown));
 }
 return "Both cost assumptions apply to buys and sells, including initial deployment. The selected valuation is held fixed. Positive CAGR changes mean higher growth at 15 bp. Positive drawdown reductions mean shallower losses at 15 bp.";
 }
};
