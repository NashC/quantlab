"use strict";
globalThis.mountSignalArchive=function(root){
 root.innerHTML='<details><summary>Search the reviewed US price archive</summary><p>Price discovery only. No total-return or historical membership approval. Load the reviewed Wave 22 coverage.json locally.</p><label>Archive report<input type="file" accept=".json"></label><label>Listing prefix<input type="search" maxlength="24"></label><label>Window<select><option>2016</option><option>2019</option></select> through 2020</label><label>Listing type<select><option value="">All listings</option><option>ETF</option><option>Common Stock</option></select></label><label><input type="checkbox">Show passing prices only</label><div role="status"></div></details>';
 const [file,q]=root.querySelectorAll("input"),year=root.querySelector("select"),out=root.querySelector("div");
 const kind=root.querySelectorAll("select")[1],pass=root.querySelector("input[type=checkbox]");
 let data,revision=0;
 function draw(){
  if(!data)return;
  out.replaceChildren();
  const matches=Object.entries(data.listing).filter(([k,v])=>(!kind.value||kind.value===v.kind)&&k.startsWith(q.value.trim().toUpperCase()));
  const accepted=matches.filter(([,v])=>!v[year.value].holds.length);
  out.textContent=matches.length+" listings · "+accepted.length+" price screens passed · "+(matches.length-accepted.length)+" held · "+data.receipts+" receipts";
  for(const [k,v] of (pass.checked?accepted:matches)){
   const r=v[year.value],p=document.createElement("p");
   p.textContent=[k,v.kind,v.venue,r.usable_sessions+" sessions",r.missing.length+" gaps",r.missing[0]?"first missing "+r.missing[0]:"",Object.keys(r.errors).join(", "),r.holds.join(", ")||"Price screen passed",v.retrieve_decode_ms!=null?v.retrieve_decode_ms+" ms archived read":""].filter(Boolean).join(" · ");
   out.append(p);
  }
 }
 q.oninput=year.onchange=kind.onchange=pass.onchange=draw;
 file.onchange=async()=>{
  const token=++revision,f=file.files[0];data=null;out.replaceChildren();
  if(!f)return;
  try{
   if(f.size>4000000)throw Error("Choose the reviewed coverage report.");
   const bytes=await f.arrayBuffer(),hash=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),x=>x.toString(16).padStart(2,"0")).join("");
   if(token!==revision||!root.contains(file))return;
   if(hash!=="86b06c9b0fea2951a22689b9a7267942b54b245e9031dba0ab50170a1a63b9e2")throw Error("Unrecognized report. Use the reviewed Wave 22 file.");
   data=JSON.parse(new TextDecoder().decode(bytes));draw();
  }catch(e){if(token===revision)out.textContent=e.message;}
 };
};
