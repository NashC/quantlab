"use strict";
globalThis.menuStudies??={};
menuStudies.valuation={
 title:"Valuation sensitivity and missing prices",
 headers:["Model","Strict CAGR","Marked CAGR","Loss CAGR","Loss minus marked (bp)","Held gaps¹","Stale days¹","Stale exits¹","Strict failure","Marked drawdown","Loss drawdown","Drawdown reduction (pp)"],
 render({group,find,put,label,pct,loss,delta,model,fee}){
 for(const r of group){
  const strict=find(r.model,fee,"strict"),marked=find(r.model,fee,"marked"),lossCase=find(r.model,fee,"loss");
  put(label(r.model),pct(strict.cagr),pct(marked.cagr),pct(lossCase.cagr),delta(lossCase.cagr,marked.cagr,10000),
   +marked.held_gaps,+marked.stale_days,+marked.stale_exits,strict.reason||"None",loss(marked.drawdown),loss(lossCase.drawdown),delta(marked.drawdown,lossCase.drawdown));
 }
 return group.filter(r=>find(r.model,fee,"strict").reason).length+" strict results blocked · "+group.filter(r=>+find(r.model,fee,"marked").stale_exits>0).length+" models with stale exits. All three valuations use the selected fee. ¹ Counts come from the marked run. Strict requires an eligible observed close. Marked uses adjusted returns or carries the last mark. Loss writes stale positions down to zero at a scheduled sale. Neither scenario verifies proceeds.";
 }
};
