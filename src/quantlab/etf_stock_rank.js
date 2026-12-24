"use strict";
globalThis.stockStudies??={};
stockStudies.rank={
 "file": "RANK_STRESS",
 "hash": "307cf65f66f1473e098fcee674e46f2bd924fb768b5ca1e29d74b3a8e271573e",
 "title": "Strategy rankings under recovery assumptions",
 "note": "2011–2020 · $1 million · 5 bp trading costs · five-session cash delay. Before and after refer to the latest 100 exit reviews. Efficiency uses a different eligible population. Recovery rates are hypothetical.",
 "labels": [
  "Rank",
  "Model",
  "Prior rank",
  "Rank gain",
  "CAGR",
  "Prior CAGR",
  "Change (bp)",
  "Across 8 cases (bp)",
  "Drawdown",
  "Estimated",
  "Stressed",
  "Other gaps"
 ],
 render(data,{choose,put,pct,num}){
 const t=choose("Terminal recovery","terminal",["0.0","0.5","0.9","1.0"],pct);
 const o=choose("Other gap recovery","other",["0.0","1.0"],pct);
 const rows=data.filter(r=>r.terminal===t&&r.other===o).sort((a,b)=>a.rank-b.rank);
 function spread(r){
  const rates=data.filter(v=>v.model===r.model).map(v=>+v.cagr);
  return Math.max(...rates)-Math.min(...rates);
 }
 for(const r of rows)put(+r.rank,r.model,+r.rank_before,r.rank_before-r.rank,pct(r.cagr),pct(r.cagr_before),num(r.change_bp),num(spread(r)*10000),pct(-r.drawdown),r.estimated,r.stressed,r.other_gaps);
 return rows.map(r=>{
  const rates=data.filter(v=>v.model===r.model).map(v=>+v.cagr);
  return r.model+" "+pct(Math.min(...rates))+" to "+pct(Math.max(...rates));
 }).join(" · ")+" across all eight scenarios.";
 }
};
