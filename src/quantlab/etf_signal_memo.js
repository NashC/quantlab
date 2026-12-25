"use strict";
globalThis.signalMemo=async function(run,profile,rows,coverage,years,minimum){
 const recipe=await signalProfileRecord(run,profile);
 const report={recipe,scope:signalScope(run),cutoff:"2020-12-31",basis:"Retrospective discovery only. Historical checks use full parent universes, strict valuation and annual resets.",
  ranking:"Minimum CAGR difference from SPY across costs and lookbacks. Returns and weights are fractions.",
  rows,coverage,years,minimum};
 return {report,check:await signalMemoCheck(report)};
};
globalThis.signalMemoCheck=async function(report){
 const text=JSON.stringify(report,(_,v)=>typeof v==="number"?+v.toFixed(10):v);
 const bytes=await crypto.subtle.digest("SHA-256",new TextEncoder().encode(text));
 const check=Array.from(new Uint8Array(bytes),v=>v.toString(16).padStart(2,"0")).join("");
 return check;
};
globalThis.downloadSignalMemo=function(memo){
 const a=document.createElement("a");
 a.download=(memo.report.type==="portfolio-blend"?"QuantLab-blend-":"QuantLab-weighting-")+memo.check.slice(0,12)+".json";
 a.href=URL.createObjectURL(new Blob([JSON.stringify(memo,null,2)],{type:"application/json"}));
 a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000);
};
