"use strict";
globalThis.stockStudies??={};
stockStudies.stress={
 file:"MARK_STRESS",
 hash:"b6d258952cd445e44a2737a358cb02cc73f37a9ce7cbac84fed1b2be198bd406",
 title:"Recovery and provisional extremes",
 note:"2011–2020 · 5 bp costs · five-session terminal delay. Compare four models under identical recovery assumptions. Extreme moves have no independent confirmation. Efficiency uses a different eligible population.",
 labels:["Model","Main rank","Updated exits","Carry and indicative","Main CAGR","Provisional CAGR","Provisional minus main (bp)","Main drawdown","Provisional drawdown"],
 render(data,{choose,put,pct,num,search,reports}){
 const terminal=choose("Terminal recovery","terminal",["1.0","0.9","0.5","0.0"],pct);
 const other=choose("Other gap recovery","other",["1.0","0.0"],pct);
 const selected=data.filter(r=>r.terminal===terminal&&r.other===other);
 const main=selected.filter(r=>r.case==="marks").sort((a,b)=>a.rank-b.rank);
 for(const r of main){
  const get=k=>selected.find(x=>x.model===r.model&&x.case===k);
  const extreme=get("extremes");
  put(r.model,+r.rank,pct(get("exits").cagr),pct(get("carry").cagr),pct(r.cagr),pct(extreme.cagr),num((extreme.cagr-r.cagr)*10000),pct(-r.drawdown),pct(-extreme.drawdown));
 }
 return selected.length+" of "+data.length+" scenarios · "+main.filter(r=>selected.some(x=>x.model===r.model&&x.case==="extremes"&&x.rank!==r.rank)).length+" models changed rank under provisional returns.";
 }
};
