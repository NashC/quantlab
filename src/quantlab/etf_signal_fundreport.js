"use strict";
globalThis.signalFundReport=async function(config,searchCheck,winner,share,accounts){
 const report={type:"guided-allocation",version:1,data:signalDataHash,searchCheck,config,trainingWinner:winner,
  share,valuation:"strict",units:"Fractional returns and weights. Account and ledger amounts per initial dollar.",
  scope:"Retrospective discovery through 2020-12-31. Excludes personal holdings.",accounts};
 const snapshot=JSON.parse(JSON.stringify(report,(_,v)=>{
  if(typeof v==="number"&&!Number.isFinite(v))throw Error("Invalid report number.");
  return v;
 }));
 return {report:snapshot,check:await signalMemoCheck(snapshot)};
};
globalThis.downloadFundReport=function(record){
 const link=document.createElement("a");
 link.download=(record.report.type==="gold"?"QuantLab-gold-":record.report.type==="guided-comparison"?"QuantLab-comparison-":"QuantLab-allocation-")+record.check.slice(0,12)+".json";
 link.href=URL.createObjectURL(new Blob([JSON.stringify(record,null,2)],{type:"application/json"}));
 link.click();setTimeout(()=>URL.revokeObjectURL(link.href),30000);
};
