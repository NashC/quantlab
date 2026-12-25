"use strict";
globalThis.signalSizeLimits=function(row,limits){
 if(row.net.reason)return row.net.reason;
 if(row.equal?.reason)return "Equal-weight comparison blocked";
 const names={drawdown:"drawdown",volatility:"volatility",turnover:"turnover",largest:"ETF weight"};
 const fields=Object.keys(limits).filter(k=>limits[k]!=="");
 if(!fields.length)return "No limits";
 if(fields.some(k=>!Object.hasOwn(names,k)||(["largest","drawdown"].includes(k)&&limits[k]>100)))
  throw Error("Invalid sizing limit.");
 const failed=signalLimitBreaches({...row.net,largest:row.largest},limits);
 return failed.length?failed.map(k=>names[k]).join(", "):"Within limits";
};
globalThis.mountSizeLimits=function(box,rows,add,pct,render){
 const fields={},grid=add("div","",box);grid.className="grid";
 for(const [k,name] of Object.entries({drawdown:"Drawdown ceiling (%)",volatility:"Volatility ceiling (%)",turnover:"Turnover ceiling (%)",largest:"ETF target ceiling (%)"})){
  const input=fields[k]=add("input","",add("label",name,grid));
  input.type="number";input.min="0";input.step="any";
  if(k==="largest"||k==="drawdown")input.max="100";
  input.oninput=update;
 }
 const summary=add("p","",box),results=add("div","",box);
 function update(){
  results.replaceChildren();
  const limits={};
  for(const [k,input] of Object.entries(fields)){
   if(!input.checkValidity()){summary.textContent="Use nonnegative percentages. ETF weights and drawdowns cannot exceed 100%.";return;}
   limits[k]=input.value===""?"":input.valueAsNumber;
  }
  const checks=rows.map(row=>signalSizeLimits(row,limits));
  summary.textContent=Object.values(limits).some(v=>v!=="")?
   checks.filter(x=>x==="Within limits").length+" of "+rows.length+" allocations within historical limits.":"Enter optional limits to flag historical breaches.";
  render(results,checks);
 }
 update();
};
