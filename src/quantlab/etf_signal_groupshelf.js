"use strict";
globalThis.mountGroupShelf=function(parent,add,replay){
 const prefix="quantlab.comparison.v1.";
 const shelf=document.createElement("details");
 parent.after(shelf);
 add("summary","Saved comparisons on this browser",shelf);
 add("p","Stored locally on this browser and site. Reload the same cache before opening. Download JSON for a portable copy.",shelf);
 const list=add("div","",shelf),note=add("p","",shelf);
 function draw(){
  list.replaceChildren();note.textContent="";
  try{
   const keys=Object.keys(localStorage).filter(k=>k.startsWith(prefix)).sort();
   if(!keys.length)list.textContent="No saved comparisons.";
   for(const key of keys){
    const raw=localStorage.getItem(key),row=add("div","",list);
    const open=add("button","Unavailable comparison",row);
    open.type="button";open.disabled=true;
    try{
     const {report,check}=JSON.parse(raw);
     if(!/^[a-f0-9]{64}$/.test(check)||key!==prefix+check||report.type!=="guided-comparison"||report.version!==1||!Array.isArray(report.records)||!report.records.length||report.records.length>10)throw Error();
     const first=report.records[0].report;
     if(typeof first.config.key!=="string"||!Number.isFinite(first.config.bp))throw Error();
     open.textContent="Verify and reopen · "+first.config.key+" · "+first.config.frequency+" · "+first.config.bp+" bp · "+report.records.length+" allocations · "+check.slice(0,12);
     open.disabled=report.data!==signalDataHash;
     if(open.disabled)add("span","Different data cache",row);
    }catch{}
    const unchanged=()=>localStorage.getItem(key)===raw;
    open.onclick=()=>replay(new Blob([raw]),unchanged);
    const remove=add("button","Remove saved comparison",row);remove.type="button";
    remove.onclick=()=>{
     try{if(unchanged())localStorage.removeItem(key);draw();}
     catch{note.textContent="Removal failed. Check browser storage.";}
    };
   }
  }catch{note.textContent="Browser storage unavailable.";}
 }
 shelf.ontoggle=()=>{if(shelf.open)draw();};
 draw();
 return bundle=>{
  const raw=JSON.stringify(bundle);
  if(new Blob([raw]).size>2000000)throw Error("Comparison exceeds the replay size limit.");
  try{localStorage.setItem(prefix+bundle.check,raw);}
  catch{throw Error("Cannot save locally. Download comparison JSON instead.");}
  draw();shelf.open=true;
 };
};
