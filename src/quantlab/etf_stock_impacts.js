"use strict";
globalThis.stockStudies??={};
stockStudies.impacts={
 file:"SHOCK_IMPACT",
 hash:"2879eb917a5de0437c26de9fd51c51943d15b1becb3a9fd99421b851fb4ef9ac",
 title:"Individual event impacts",
 note:"Full recovery under the 16-event treatment. Each change is CAGR with the move minus CAGR excluding only that move. Later portfolio decisions can change, so these effects cannot be added. Only exposed models have omission runs.",
 labels:["Ticker","Session","Model","CAGR impact (bp)","Included CAGR","Implied omitted CAGR","Nearby event"],
 render(data,{choose,put,pct,num,search,reports}){
 const model=choose("Model","model",["All",...new Set(data.map(r=>r.model))]);
 const side=choose("Effect on CAGR","side",["Both","Increase","Decrease"]);
 const query=search();
 const rows=data.filter(r=>(model==="All"||r.model===model)&&r.code.includes(query)&&(side==="Both"||(side==="Increase"?+r.delta_bp>0:+r.delta_bp<0))).sort((a,b)=>Math.abs(b.delta_bp)-Math.abs(a.delta_bp));
 const refs=reports.get("shocks")?.filter(r=>r.case==="events"&&r.terminal==="1.0"&&r.other==="1.0");
 const reviews=reports.get("evidence");
 for(const r of rows){
  const ref=refs?.find(x=>x.model===r.model);
  const review=reviews?.find(x=>x.code===r.code&&x.session===r.session);
  put(r.code,r.session,r.model,num(r.delta_bp),ref?pct(ref.cagr):"—",ref?pct(ref.cagr-r.delta_bp/10000):"—",review?.event||"—");
 }
 return rows.length+" of "+data.length+" comparisons by absolute impact · always full recovery, independent of the scenario controls."+(refs&&reviews?"":" Load the shock stress and review files for all columns.");
 }
};
