"use strict";
globalThis.signalDataHash="2d6a43d8db51275863d8c605ad01f46a0ab212424da46b32c6d21d85cd8aad47";
globalThis.signalRecord=async function(run){
 if(run.recipePending)throw Error("Compare valid portfolio settings first or uncheck Include portfolio.");
 const {menu,valuation,bp,settings,targets,results}=run;
 const inputs={version:run.subset?3:run.recipe?2:1,data:signalDataHash,menu,valuation,bp,settings};
 if(run.subset)inputs.subset=run.subset;
 if(run.recipe)inputs.portfolio=run.recipe.config;
 // Persist settings and a digest only. Compare normalized paths at 10 decimal places.
 const proof=JSON.stringify([inputs,targets,results,...(run.recipe?[run.recipe]:[])],(k,v)=>typeof v==="number"&&Number.isFinite(v)?+v.toFixed(10):v);
 const bytes=await crypto.subtle.digest("SHA-256",new TextEncoder().encode(JSON.stringify(inputs)+"\n"+proof));
 return {...inputs,check:Array.from(new Uint8Array(bytes),b=>b.toString(16).padStart(2,"0")).join("")};
};
globalThis.downloadSignal=function(record){
 const link=document.createElement("a");
 link.download="QuantLab-"+record.settings.rule+"-"+record.check.slice(0,12)+".json";
 link.href=URL.createObjectURL(new Blob([JSON.stringify(record,null,2)],{type:"application/json"}));
 link.click();setTimeout(()=>URL.revokeObjectURL(link.href),30000);
};
