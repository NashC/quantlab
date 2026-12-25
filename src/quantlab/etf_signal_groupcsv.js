"use strict";
globalThis.signalGroupCSV=function(rows){
 const fields=["allocation_id","universe","start","end","frequency","fee_bp","rule","share","net_cagr","max_drawdown_loss","volatility","turnover","fees_usd","end_usd","vs_equal_usd","equal_block"];
 function cell(v){
  if(typeof v==="number"){
   if(!Number.isFinite(v))throw Error("Invalid comparison value.");
   return String(v);
  }
  const text=String(v).replace(/[\r\n]+/g," ");
  return '"'+(/^\s*[=+@-]/.test(text)?"'":"")+text.replaceAll('"','""')+'"';
 }
 const lines=rows.map(r=>{
  const v=r.selected;
  return [r.id,r.universe,r.start,r.end,r.frequency,r.fee_bp,r.model,r.share,v.cagr,v.drawdown,v.volatility,v.turnover,
   10000*v.fees,10000*v.nav,r.equal.reason?"":10000*(v.nav-r.equal.nav),r.equal.reason||""].map(cell).join(",");
 });
 return [fields.join(","),...lines].join("\r\n")+"\r\n";
};
