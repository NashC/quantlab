"use strict";
globalThis.mountStockStudies=function(root){
 const container=root.querySelector("details");
 const input=root.querySelector("input"),panels=root.querySelector("article"),status=root.querySelector("p[role]");
 const jump=root.querySelector("#stockJump");
 let revision=0;
 function append(parent,tag,value=""){
  const node=document.createElement(tag);
  node.textContent=value;parent.append(node);return node;
 }
 const num=x=>Number(x).toFixed(2),pct=x=>num(x*100)+"%";
 function panel(key,study,data,reports){
  const box=document.createElement("div");
  box.id="stock_"+key;
  append(box,"h3",study.title);
  append(box,"p",study.note);
  const controls=append(box,"div");controls.className="grid";
  const summary=append(box,"p");summary.className="callout";
  const scroll=append(box,"div");scroll.className="scroll";scroll.style.maxHeight="360px";
  const table=append(scroll,"table"),head=table.createTHead().insertRow(),body=table.createTBody();
  for(const label of study.labels)append(head,"th",label);
  function choose(label,id,values,format=v=>v){
   const existing=controls.querySelector("#stock_"+key+"_"+id);
   if(existing)return existing.value;
   const select=append(append(controls,"label",label),"select");
   select.id="stock_"+key+"_"+id;
   for(const value of values)select.add(new Option(format(value),value));
   return select.value;
  }
  function search(){
   if(!controls.querySelector("input")){
    const field=append(append(controls,"label","Ticker contains"),"input");
    field.type="search";field.autocomplete="off";field.oninput=update;
   }
   return controls.querySelector("input").value.trim().toUpperCase();
  }
  function put(...values){
   const tr=body.insertRow();
   for(const value of values)tr.insertCell().textContent=value;
  }
  function update(){
   scroll.scrollTop=0;body.replaceChildren();
   summary.textContent=study.render(data,{choose,put,num,pct,search,reports});
  }
  controls.onchange=update;update();
  return box;
 }
 function clear(){
  revision++;input.value="";status.textContent="";jump.replaceChildren();panels.replaceChildren();
 }
 container.querySelector("button").onclick=clear;
 input.onchange=async()=>{
  const files=Array.from(input.files);clear();
  const id=revision;
  if(!files.length)return;
  try{
   if(files.length>10)throw Error("Choose up to ten reports.");
   const found=new Map();
   for(const file of files){
    if(file.size>1000000)throw Error("Choose the original small research reports.");
    const bytes=await file.arrayBuffer();
    const digest=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),b=>b.toString(16).padStart(2,"0")).join("");
    if(id!==revision)return;
    const key=Object.keys(stockStudies).find(k=>stockStudies[k].hash===digest);
    if(!key||found.has(key))throw Error("Duplicate or unrecognized file. Select unchanged reports from the listed versions.");
    // Only these byte-identical, unquoted handoff CSVs reach the parser.
    const [header,...lines]=new TextDecoder().decode(bytes).trim().split(/\r?\n/);
    const fields=header.split(",");
    found.set(key,lines.map(line=>{
     const cells=line.split(",");
     if(cells.length!==fields.length)throw Error("Unexpected report format.");
     return Object.fromEntries(fields.map((field,i)=>[field,cells[i]]));
    }));
   }
   const views=Object.entries(stockStudies).filter(([k,s])=>found.has(s.source||k))
    .map(([k,s])=>panel(k,s,found.get(s.source||k),found));
   panels.replaceChildren(...views);
   if(views.length>1)for(const box of views){
    const button=append(jump,"button",box.querySelector("h3").textContent);
    button.type="button";button.onclick=()=>{box.tabIndex=-1;box.focus();box.scrollIntoView({block:"start"});};
   }
   status.textContent=found.size+" reports matched to original files · 2011–2020 discovery only";
  }catch(e){if(id===revision)status.textContent=e.message;}
 };
};
