"use strict";
globalThis.signalSizeCSV=function(rows,r,config,check){
 const records=rows.map(v=>{
  const s=v.stressed,c=v.capture;
  const item={search_id:check,selection:config.fixed?"fixed":"search",universe:config.key,model:r.winner.rule,lookback:r.winner.lookback,positions:r.winner.count,
   start:r.test,end:r.end,frequency:config.frequency,fee_bp:config.bp,share:v.share,
   valuation:"strict",spy_block:v.spyBlock,peak_target_date:v.peak,peak_target_etfs:v.code,
   up_months:c?.up.n,down_months:c?.down.n,flat_months:c?.flat,
   stress_drawdown:s?.drawdown,stress_selected_drag:s?.cost,stress_equal_drag:s?.passiveCost,
   alternate_fills:v.alternate?.fills,alternate_drawdown:v.alternate?.drawdown,alternate_equal_drawdown:v.alternate?.equalDrawdown,
   delayed_fills:v.delayed?.fills,delayed_entry:v.delayed?.first,delayed_drawdown:v.delayed?.drawdown,delayed_equal_drawdown:v.delayed?.equalDrawdown,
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
  if(typeof value==="number"){if(!Number.isFinite(value))throw Error("Invalid sizing value.");return String(value);}
  const text=String(value).replace(/[\r\n]+/g," ");
  return '"'+(/^\s*[=+@-]/.test(text)?"'":"")+text.replaceAll('"','""')+'"';
 }
 return [fields.join(","),...records.map(r=>fields.map(k=>cell(r[k])).join(","))].join("\r\n")+"\r\n";
};
globalThis.downloadSizeCSV=function(text,check,stem="sizing"){
 const a=document.createElement("a");
 a.download="QuantLab-"+stem+"-"+check.slice(0,12)+".csv";
 a.href=URL.createObjectURL(new Blob([text],{type:"text/csv;charset=utf-8"}));
 a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000);
};
