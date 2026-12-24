"use strict";
globalThis.menuStudies??={};
menuStudies.benchmarks={
 title:"Matched benchmarks",
 headers:["Model","Net CAGR","vs SPY","vs equal weight","Max drawdown","Volatility","Annual turnover","Status"],
 render({group,find,put,label,pct,loss,delta,model,fee}){
 const spy=find("SPY"),equal=find("equal");
 for(const r of group)put(label(r.model),pct(r.cagr),delta(r.cagr,spy.cagr),delta(r.cagr,equal.cagr),
  loss(r.drawdown),pct(r.volatility),pct(r.turnover),r.reason||"Available");
 return group.filter(r=>r.reason).length+" of "+group.length+" results blocked. "+(equal.reason?"Equal weight is blocked, so its comparisons are unavailable. ":"")+"Differences are percentage points of net CAGR. Annual one-way turnover excludes initial deployment.";
 }
};
