"use strict";
globalThis.signalGroupReplay=async function(file,pack,label,pause){
 if(file.size>2000000)throw Error("Choose a comparison under 2 MB.");
 let parsed;
 try{parsed=JSON.parse(await file.text());}catch{throw Error("Expected a comparison JSON file.");}
 const {report,check}=parsed||{};
 if(report?.type!=="guided-comparison"||report.version!==1||report.data!==signalDataHash||
    !Array.isArray(report.records)||!report.records.length||report.records.length>10||
    new Set(report.records.map(v=>v?.check)).size!==report.records.length||await signalMemoCheck(report)!==check)throw Error("Invalid comparison file.");
 const rows=[],results=new Map();
 let first;
 for(const raw of report.records){
  await pause();
  const input=await readFundFile(new Blob([JSON.stringify(raw)]));
  first??=input;
  const {config}=input;
  const key=JSON.stringify(config);
  if(!results.has(key)){
   const {panel,menu}=signalSearchUniverse(pack,config.key);
   const r=await signalSearch(panel,menu,config,pause);
   const cycles=signalSearchCycles(panel,menu,r,config.bp);
   const search=await signalMemoCheck({data:signalDataHash,config,r,cycles});
   results.set(key,{r,panel,menu,search,cycles});
  }
  const {r,panel,menu,search}=results.get(key);
  if(search!==input.search)throw Error("Comparison search changed.");
  const record=await verifyFundImport(input,panel,menu,r);
  const [selected,equal]=record.report.accounts;
  if(selected.reason)throw Error("Selected allocation blocked.");
  rows.push({...signalGuideSnapshot(config,r,(config.fixed?"Fixed · ":"")+label(r.winner),search),record,id:record.check,selected,equal,share:input.share});
 }
 if((await signalGroupRecord(rows)).check!==check)throw Error("Comparison replay differs.");
 return {...first,rows,verifiedSearch:results.get(JSON.stringify(first.config))};
};
