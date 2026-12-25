"use strict";
globalThis.readFundFile=async function(file){
 if(!file||file.size>1000000)throw Error("Choose an allocation JSON under 1 MB.");
 let record;
 try{record=JSON.parse(await file.text());}catch{throw Error("Expected a valid allocation JSON file.");}
 if(!record?.report?.config||typeof record.check!=="string")throw Error("Missing allocation report or settings.");
 const {report:r,check}=record;
 if(r?.type!=="guided-allocation"||r.version!==1||r.data!==signalDataHash||r.valuation!=="strict"||typeof r.searchCheck!=="string"||
    !/^[a-f0-9]{64}$/.test(r.searchCheck)||!Number.isFinite(r.share)||r.share<0||r.share>1||
    await signalMemoCheck(r)!==check)throw Error("Allocation file is incompatible or has been edited.");
 const {key,frequency,looks,sizes,bp}=r.config;
 if(typeof key!=='string'||key.length>1205||![frequency,looks,sizes].every(x=>typeof x==="string"&&x.length<=60)||!Number.isFinite(bp))
  throw Error("Invalid allocation settings.");
 return {config:{key,frequency,looks,sizes,bp},search:r.searchCheck,share:r.share,check};
};
globalThis.verifyFundImport=async function(input,panel,menu,r){
 if(!r.results||r.reason)throw Error("Allocation replay blocked.");
 const plan=signalFamilyPlan(panel,menu,{...r.winner,start:r.test,end:r.end});
 const accounts=signalFundControl(panel,plan,input.share,input.config.bp);
 const rebuilt=await signalFundReport(input.config,input.search,r.winner,input.share,accounts);
 if(rebuilt.check!==input.check)throw Error("Allocation replay differs. Results withheld.");
 return rebuilt;
};
