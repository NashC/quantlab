"use strict";
globalThis.signalSizeCSV=function(rows,r,config,check){
 const records=rows.map(v=>{
  const s=v.stressed,c=v.capture;
  const item={search_id:check,universe:config.key,model:r.winner.rule,lookback:r.winner.lookback,positions:r.winner.count,
   start:r.test,end:r.end,frequency:config.frequency,fee_bp:config.bp,share:v.share,
   selected_block:v.net.reason,equal_block:v.equal.reason,cagr:v.net.cagr,drawdown:v.net.drawdown,
   volatility:v.net.volatility,turnover:v.net.turnover,fees:v.net.fees,largest_target:v.largest,
   selected_nav:v.net.nav,equal_nav:v.equal.nav,up_capture:c?.up.ratio,down_capture:c?.down.ratio,
   stress_bp:s?.rate,stress_edge:s?.edge,stress_block:s?.reason,
   alternate_frequency:v.alternate?.frequency,alternate_nav:v.alternate?.nav,alternate_equal_nav:v.alternate?.equal,
   alternate_block:v.alternate?.reason,delayed_nav:v.delayed?.nav,delayed_equal_nav:v.delayed?.equal,delay_block:v.delayed?.reason};
  for(const year of v.annual||[])for(const name of ["selected","equal","spy"])item[name+"_"+year.year]=year[name];
  return item;
 });
 const fields=[...new Set(records.flatMap(Object.keys))];
 function cell(value){
  if(value==null)return "";
  if(typeof value==="number")return String(value);
  const text=String(value).replace(/[\r\n]+/g," ");
  return '"'+(/^\s*[=+@-]/.test(text)?"'":"")+text.replaceAll('"','""')+'"';
 }
 return [fields.join(","),...records.map(r=>fields.map(k=>cell(r[k])).join(","))].join("\r\n")+"\r\n";
};
globalThis.downloadSizeCSV=function(text,check){
 const a=document.createElement("a");
 a.download="QuantLab-sizing-"+check.slice(0,12)+".csv";
 a.href=URL.createObjectURL(new Blob([text],{type:"text/csv;charset=utf-8"}));
 a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000);
};
