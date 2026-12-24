"use strict";
globalThis.stockStudies??={};
stockStudies.queue={
 file:"MARK_QUEUE",
 hash:"79ec548a99ae2eb1b9b0aaa2714b0f51f65ebf7713132cbc0971b16435e58f6d",
 title:"Remaining missing prices",
 note:"Main experimental valuation, full recovery. Exposure is prior weight in basis points. Load STOCK_MARK_REVIEW.csv alongside the queue to identify newly exposed ticker-dates. A shifted gap date does not demonstrate a repair.",
 labels:["Ticker","Session","Previous queue","Prior rule","Mean (bp)","Efficiency","Equal","Low volatility","Momentum"],
 render(data,{choose,put,pct,num,search,reports}){
 const previous=reports.get("marks");
 const seen=new Map((previous||[]).map(r=>[r.code+"|"+r.session,r]));
 const symbols=new Set((previous||[]).map(r=>r.code));
 const state=r=>!previous?"Unknown":seen.has(r.code+"|"+r.session)?"Repeated":"New date";
 const filter=choose("Date comparison","state",previous?["All","Repeated","New date"]:["All"]);
 const sort=choose("Prioritize exposure","sort",["mean_bp","efficiency","equal","lowvol","momentum"],k=>k==="mean_bp"?"Four-model mean":k);
 const q=search();
 const rows=data.filter(r=>r.code.includes(q)&&(filter==="All"||state(r)===filter)).sort((a,b)=>b[sort]-a[sort]);
 for(const r of rows){
  const old=seen.get(r.code+"|"+r.session);
  const label=state(r)==="New date"?(symbols.has(r.code)?"New date · known ticker":"New ticker"):state(r);
  put(r.code,r.session,label,old?.rule||"—",...["mean_bp","efficiency","equal","lowvol","momentum"].map(k=>num(r[k])));
 }
 return rows.length+" of "+data.length+" remaining ticker-dates"+(previous?" · "+rows.filter(r=>state(r)==="New date").length+" new dates in selection · "+(seen.size-data.filter(r=>state(r)==="Repeated").length)+" previous dates absent from the full queue.":" · Previous queue unavailable.");
 }
};
