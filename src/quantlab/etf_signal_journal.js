"use strict";
globalThis.signalSearchShelf=function(parent,launch){
 const prefix="quantlab.guide.v1.",box=document.createElement("details");
 parent.after(box);
 function draw(){
  const title=document.createElement("summary");title.textContent="Saved searches on this browser";
  box.replaceChildren(title);
  try{
   const keys=Object.keys(localStorage).filter(k=>k.startsWith(prefix));
   for(const key of keys){
    const row=document.createElement("div"),run=document.createElement("button"),remove=document.createElement("button");
    run.type=remove.type="button";remove.textContent="Remove";
    remove.onclick=()=>{localStorage.removeItem(key);draw();};
    row.append(run,remove);box.append(row);
    try{
     const raw=localStorage.getItem(key),{config,check,data}=JSON.parse(raw);
     const {key:k,frequency,looks,sizes,bp}=config;
     if(data!==signalDataHash||!(/^[a-f0-9]{64}$/.test(check))||prefix+check!==key||
        typeof k!=='string'||k.length>1225||![looks,sizes,frequency].every(v=>typeof v==="string"&&v.length<=60)||!Number.isFinite(bp))
      throw Error();
     const settings=signalFixedConfig(config);
     run.textContent="Replay "+[k+(settings.fixed?" · "+settings.fixed:""),frequency,looks+" sessions",sizes+" positions",bp+" bp"].join(" · ");
     run.onclick=()=>launch(settings,check,()=>{
      if(localStorage.getItem(key)!==raw){
       draw();throw Error("Saved search changed or was removed. Review the refreshed list.");
      }
     });
    }catch{run.disabled=true;run.textContent="Unavailable search";}
   }
   if(!keys.length)box.append("Save a completed search to replay it here.");
  }catch{box.append("Browser storage unavailable.");}
 }
 draw();
 return (config,check)=>{
  localStorage.setItem(prefix+check,JSON.stringify({config,check,data:signalDataHash}));
  draw();box.open=true;
 };
};
