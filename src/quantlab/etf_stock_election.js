"use strict";
globalThis.stockStudies??={};
stockStudies.election={
 file:"SHOCK_STRESS",
 source:"shocks",
 title:"Southern Union election sensitivity",
 note:"Full recovery with the 16 event-linked moves. Compare the default ETE unit valued at $41.32 before costs with a hypothetical $44.25 cash election. A model without exposure has no election effect. No actual investor election is inferred.",
 labels:["Model","Applied","Default CAGR","Cash CAGR","Cash minus default (bp)","Default drawdown","Cash drawdown"],
 render(data,{choose,put,pct,num,search,reports}){
 const unit=41.32*(1-5/10000),prior=41.10;
 const full=data.filter(r=>r.terminal==="1.0"&&r.other==="1.0");
 const changes=[];
 for(const cash of full.filter(r=>r.case==="cash")){
  const base=full.find(r=>r.model===cash.model&&r.case==="events");
  if(!base||base.sug_applied!==cash.sug_applied)throw Error("Southern Union exposure differs between runs.");
  const change=(cash.cagr-base.cagr)*10000;
  const used=cash.sug_applied==="True";
  if(used)changes.push(Math.abs(change));
  put(cash.model,used?"Yes":"No",pct(base.cagr),pct(cash.cagr),used?num(change):"—",pct(-base.drawdown),pct(-cash.drawdown));
 }
 return changes.length+" exposed models · largest absolute CAGR change "+num(Math.max(...changes))+" bp. Against the $41.10 prior close, the modeled unit after the 5 bp sale fee returned "+pct(unit/prior-1)+" versus "+pct(44.25/prior-1)+" for cash. These are event returns, separate from portfolio CAGR.";
 }
};
