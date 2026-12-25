"use strict";
globalThis.signalGroupView=function(rows,order,query){
 const directions={cagr:-1,drawdown:1,turnover:1,volatility:1};
 if(order!=="added"&&!Object.hasOwn(directions,order))throw Error("Unknown comparison order.");
 if(rows.some(r=>signalGuideDifferences(rows[0],r).length))throw Error("Comparison settings differ.");
 const term=query.trim().toLowerCase();
 const percent=/^(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+) *%$/.test(term);
 const view=percent?rows.filter(r=>Number((r.share*100).toFixed(2))===parseFloat(term)):rows.filter(r=>(r.model+" "+(r.share*100).toFixed(2)+"% "+r.id).toLowerCase().includes(term));
 if(order!=="added"){
  if(view.some(r=>!Number.isFinite(r.selected[order])))throw Error("Missing ranking metric.");
  view.sort((a,b)=>directions[order]*(a.selected[order]-b.selected[order]));
 }
 return view;
};
