"use strict";
globalThis.stockStudies??={};
stockStudies.marks={
 file:"MARK_REVIEW",
 hash:"6c3e578e4d0653eb2e80b9d6b5ebf76ce46161c705531108615d5e1065814fcd",
 title:"Valuation versus trade eligibility",
 note:"A modeled return can change a position’s value. It never authorizes a trade. Actual order eligibility still depends on the original return and volume checks. Empty returns remain unknown.",
 labels:["Ticker","Session","Prior cause","Rule","Treatment","Modeled return","Trade permission added","In main gap queue"],
 render(data,{choose,put,pct,num,search,reports}){
 const group=choose("Treatment","group",["All","Main estimate","Provisional only","No mark"]);
 const rule=choose("Rule","rule",["All",...new Set(data.map(r=>r.rule))]);
 const q=search();
 const kind=r=>r.provisional_only==="True"?"Provisional only":r.mark===""?"No mark":"Main estimate";
 const queue=reports.get("queue");
 const remaining=new Set((queue||[]).map(r=>r.code+"|"+r.session));
 const rows=data.filter(r=>r.code.includes(q)&&(group==="All"||kind(r)===group)&&(rule==="All"||r.rule===rule));
 for(const r of rows)put(r.code,r.session,r.cause,r.rule,kind(r),r.mark===""?"—":pct(r.mark),"None",queue?(remaining.has(r.code+"|"+r.session)?"Yes":"No"):"Unknown");
 return rows.length+" of "+data.length+" prior ticker-dates · "+rows.filter(r=>kind(r)==="Main estimate").length+" with main estimates · "+rows.filter(r=>kind(r)==="Provisional only").length+" provisional · "+rows.filter(r=>kind(r)==="No mark").length+" without a mark.";
 }
};
