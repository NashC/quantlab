"use strict";
globalThis.signalGroupRecord=async function(rows){
 if(!rows.length||rows.length>10||new Set(rows.map(r=>r.id)).size!==rows.length||
    rows.some(r=>signalGuideDifferences(rows[0],r).length||r.record?.check!==r.id))
  throw Error("Choose 1–10 distinct matched allocations.");
 const records=structuredClone(rows.map(r=>r.record));
 for(const item of records){
  if(item.report.data!==signalDataHash||item.report.type!=="guided-allocation"||await signalMemoCheck(item.report)!==item.check)
   throw Error("Allocation changed. Replay it before export.");
 }
 const report={type:"guided-comparison",version:1,data:signalDataHash,records};
 return {report,check:await signalMemoCheck(report)};
};
