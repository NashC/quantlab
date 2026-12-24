"use strict";
globalThis.stockStudies??={};
stockStudies.orders={
 file:"MARK_STRESS",
 source:"stress",
 title:"Blocked orders and missing position values",
 note:"Full assumed recovery for both gap types. Counts are model events, so the same ticker and date can occur more than once. A rejected purchase differs from an existing position without a usable return.",
 labels:["Model","Updated exit gaps","Selected gaps","Gap change","Updated exit blocks","Selected blocks","Block change"],
 render(data,{choose,put,pct,num,search,reports}){
 const treatment=choose("Compare with updated exits","case",["marks","carry","extremes"],k=>({marks:"Main marks",carry:"Carry and indicative",extremes:"Provisional extremes"})[k]);
 const selected=data.filter(r=>r.terminal==="1.0"&&r.other==="1.0");
 let before=0,after=0,blocked=0;
 for(const r of selected.filter(r=>r.case===treatment)){
  const prior=selected.find(x=>x.case==="exits"&&x.model===r.model);
  put(r.model,prior.gaps,r.gaps,r.gaps-prior.gaps,prior.blocked,r.blocked,r.blocked-prior.blocked);
  before+=+prior.gaps;after+=+r.gaps;blocked+=+r.blocked;
 }
 return "Position gap events across models · "+before+" → "+after+" · "+blocked+" blocked orders in the selected treatment.";
 }
};
