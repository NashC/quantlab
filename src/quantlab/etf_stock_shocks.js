"use strict";
globalThis.stockStudies??={};
stockStudies.shocks={
 file:"SHOCK_STRESS",
 hash:"a1aa52d98a5db94b78280848b72ecebb85b0e5eee1e9a788382b9f5ff1def0f3",
 title:"How flagged moves affect rankings",
 note:"2011–2020 · 5 bp costs · five-session terminal delay. Treatments are cumulative. The base includes Southern Union. Distribution adds the DS spin-off assumption. Price scale also adds the CEMP hypothesis. The final treatment adds 82 remaining moves. Step change compares each treatment with the preceding treatment at identical recoveries. Efficiency has different filing coverage.",
 labels:["Model","Rank","CAGR","Change vs base (bp)","Step change (bp)","Drawdown","Gap events","CAGR range across recoveries"],
 render(data,{choose,put,pct,num,search,reports}){
 const treatment=choose("Valuation treatment","treatment",["events","base","distribution","basis","all"],k=>({events:"16 event-linked moves",base:"Base",distribution:"Distribution",basis:"Price scale",all:"All flagged moves"})[k]);
 const t=choose("Terminal recovery","terminal",["1.0","0.9","0.5","0.0"],pct);
 const o=choose("Other recovery","other",["1.0","0.0"],pct);
 const prior={events:"base",distribution:"events",basis:"distribution",all:"basis"}[treatment];
 const same=data.filter(r=>r.terminal===t&&r.other===o);
 const rows=same.filter(r=>r.case===treatment).sort((a,b)=>a.rank-b.rank);
 for(const r of rows){
  const original=same.find(x=>x.model===r.model&&x.case==="base");
  const previous=same.find(x=>x.model===r.model&&x.case===prior);
  const rates=data.filter(x=>x.model===r.model&&x.case===treatment).map(x=>+x.cagr);
  put(r.model,+r.rank,pct(r.cagr),num(10000*(r.cagr-original.cagr)),previous?num(10000*(r.cagr-previous.cagr)):"—",pct(-r.drawdown),r.gaps,pct(Math.min(...rates))+" to "+pct(Math.max(...rates)));
 }
 return rows.reduce((n,r)=>n+Number(r.gaps),0)+" gap events across four models · 160 matched runs. The four cash elections are compared separately.";
 }
};
