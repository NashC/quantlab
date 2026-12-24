"use strict";
globalThis.stockStudies??={};
stockStudies.orders={
 file:"MARK_STRESS",
 source:"stress",
 title:"Blocked orders and missing position values",
 note:"Blocks are requested buys or sells with zero trading capacity. Partially filled orders are excluded. Gaps count positions without usable returns. Both counts can repeat a ticker-date across models.",
 labels:["Model","Updated exit gaps","Selected gaps","Gap change","Updated exit blocks","Selected blocks","Block change"],
 render(data,{choose,put,pct,num,search,reports}){
 const treatment=choose("Compare with updated exits","case",["marks","carry","extremes"],k=>({marks:"Main marks",carry:"Carry and indicative",extremes:"Provisional extremes"})[k]);
 const terminal=choose("Terminal recovery","terminal",["1.0","0.9","0.5","0.0"],pct);
 const other=choose("Other gap recovery","other",["1.0","0.0"],pct);
 const selected=data.filter(r=>r.terminal===terminal&&r.other===other);
 let before=0,after=0,blocked=0,priorBlocks=0;
 for(const r of selected.filter(r=>r.case===treatment)){
  const prior=selected.find(x=>x.case==="exits"&&x.model===r.model);
  put(r.model,prior.gaps,r.gaps,r.gaps-prior.gaps,prior.blocked,r.blocked,r.blocked-prior.blocked);
  priorBlocks+=+prior.blocked;before+=+prior.gaps;after+=+r.gaps;blocked+=+r.blocked;
 }
 return "Position gap events across models · "+before+" → "+after+" · "+blocked+" blocked orders vs "+priorBlocks+" with updated exits.";
 }
};
