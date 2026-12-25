"use strict";
globalThis.signalLimitBreaches=function(account,limits){
 const failed=[];
 for(const [key,value] of Object.entries(limits)){
  if(value==="")continue;
  if(!Number.isFinite(value)||value<0)throw Error("Use nonnegative percentages.");
  if(!Number.isFinite(account[key])||Math.abs(account[key])*100>value+1e-10)failed.push(key);
 }
 return failed;
};
globalThis.mountFundLimits=function(parent,state,rows,add,table){
 const box=add("details","",parent);add("summary","Check portfolio limits",box);
 add("p","Optional historical limits in percent. Blank fields are ignored. The check does not change positions or rank results.",box);
 const fields={},limits=state.limits??={};
 for(const [k,name] of Object.entries({drawdown:"Maximum loss from peak (%)",volatility:"Maximum annual volatility (%)",turnover:"Maximum annual turnover (%)"})){
  const field=fields[k]=add("input","",add("label",name,box));
  Object.assign(field,{type:"number",min:"0",step:"any",value:limits[k]??""});
  field.oninput=render;
 }
 const results=add("div","",box);
 function render(){
  results.replaceChildren();
  const next={};
  for(const [k,f] of Object.entries(fields)){
   if(f.validity.badInput||!f.checkValidity()){add("p","Use nonnegative percentages.",results);return;}
   next[k]=f.value===""?"":f.valueAsNumber;
  }
  Object.assign(limits,next);
  if(Object.values(limits).every(x=>x===""))return;
  const line=table(["Portfolio","Strategy share","Limits exceeded","Actual vs limit"],results);
  for(const item of rows){
   const failed=signalLimitBreaches(item.selected,limits);
   line([item.model,(item.share*100).toFixed(2)+"%",failed.join(", ")||"None",failed.map(k=>Number.isFinite(item.selected[k])?
    (Math.abs(item.selected[k])*100).toFixed(2)+"% vs "+limits[k]+"%":"Unavailable").join(", ")||"—"]);
  }
 }
 render();
};
