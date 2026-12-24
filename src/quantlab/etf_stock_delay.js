"use strict";
globalThis.stockStudies??={};
stockStudies.delay={
 "file": "PAYMENT_DELAYS",
 "hash": "54c4e24a9a2e9b7b2de23c348efe2422cb3d5c28103110c68c4bea67c8442f23",
 "title": "Modeled settlement delays",
 "note": "Earlier study using 59 gross estimates · $1 million · 5 bp trading costs. A receivable counts toward value but cannot fund trades until release. Delays are modeled trading sessions. Actual payment dates are unverified.",
 "labels": [
  "Model",
  "Sessions",
  "CAGR change (bp)",
  "Peak pending",
  "Affected months",
  "Events",
  "Unresolved"
 ],
 render(data,{choose,put,pct,num}){
 const recovery=choose("Other missing returns","recovery",["0.0","1.0"],pct);
 const model=choose("Model","model",["All",...new Set(data.map(r=>r.model))]);
 const lag=choose("Trading sessions","lag",["All","0","2","5","10","20"]);
 const rows=data.filter(r=>(lag==="All"||r.lag===lag)&&r.recovery===recovery&&(model==="All"||r.model===model));
 for(const r of rows)put(r.model,r.lag,num(r.cagr_delta_bp),pct(r.max_pending),r.affected_months,r.events,r.unresolved);
 const deltas=rows.map(r=>Number(r.cagr_delta_bp));
 return rows.length+" modeled results · "+num(Math.min(...deltas))+" to "+num(Math.max(...deltas))+" bp. All changes are relative to immediate availability under the same recovery assumption.";
 }
};
