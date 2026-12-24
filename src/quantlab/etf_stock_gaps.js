"use strict";
globalThis.stockStudies??={};
stockStudies.gaps={
 ...{
 "file": "RANK_GAPS",
 "hash": "ba2376900281c9fbd96c79023e89d82ed9dea14a371719909c2b21c4c7d1ef71",
 "title": "Missing price exposures",
 "note": "Select a gap cause and sort by portfolio exposure. Basis points measure pre-gap weights. Adding weights across dates does not measure loss. Zero exposure in one model can coexist with a gap in another.",
 "labels": [
  "Ticker",
  "Session",
  "Cause",
  "Mean (bp)",
  "Efficiency",
  "Equal",
  "Low volatility",
  "Momentum"
 ]
},
 render(data,{choose,put,pct,num}){
 const cause=choose("Cause","cause",["All",...new Set(data.map(r=>r.cause))]);
 const sort=choose("Sort by exposure","sort",["mean_bp","efficiency","equal","lowvol","momentum"],v=>v==="mean_bp"?"Four-model mean":v);
 const rows=data.filter(r=>cause==="All"||r.cause===cause).sort((a,b)=>b[sort]-a[sort]);
 for(const r of rows)put(r.code,r.session,r.cause,...["mean_bp","efficiency","equal","lowvol","momentum"].map(k=>num(r[k])));
 return rows.length+" observations · "+new Set(rows.map(r=>r.code)).size+" distinct tickers · "+rows.filter(r=>+r[sort]>0).length+" with positive selected exposure.";
 }
};
