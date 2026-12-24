"use strict";
globalThis.stockStudies??={};
stockStudies.evidence={
 file:"SHOCK_REVIEW",
 hash:"205da2b8e25e2f27db42020809eedfb2ef26c81306bf99fd1028822538b38ef2",
 title:"Evidence for flagged moves",
 note:"Nearby SEC announcements support timing only. They cannot confirm a price, establish causality or permit a trade. Exposure is cumulative mean pre-gap weight across dates. It does not measure loss.",
 labels:["Ticker","Session","Mean (bp)","Classification","Event","Source"],
 render(data,{choose,put,pct,num,search,reports}){
 const kind=choose("Classification","kind",["All","event","unverified","unreviewed","distribution","basis"]);
 const q=search();
 const rows=data.filter(r=>(kind==="All"||kind===r.classification)&&r.code.includes(q)).sort((a,b)=>b.mean_bp-a.mean_bp);
 const weight=rs=>rs.reduce((v,r)=>v+Number(r.mean_bp),0);
 const linked=data.filter(r=>r.classification==="event");
 for(const r of rows)put(r.code,r.session,num(r.mean_bp),r.classification,r.event||"—",r.source||"—");
 return rows.length+" displayed · "+pct(weight(rows)/weight(data))+" of total flagged exposure. Across all "+data.length+" moves, "+linked.length+" event-linked observations represent "+pct(weight(linked)/weight(data))+".";
 }
};
