"use strict";
globalThis.signalPeerIndex=function(menu){
 const byCode=new Map(),dates=Object.keys(menu.targets.equal).sort();
 for(const d of dates){
  for(const [code,w] of Object.entries(menu.targets.equal[d][1])){
   if(!(w>0))continue;
   if(!byCode.has(code))byCode.set(code,[]);
   byCode.get(code).push(d);
  }
 }
 return [...byCode.keys()].sort().map(code=>{
  const active=byCode.get(code);
  return {code,first:active[0],last:active.at(-1),count:active.length,total:dates.length};
 });
};
globalThis.mountPeerFinder=function(box,menu,field,add){
 const label=add("label","Find an ETF by ticker",box),q=add("input","",label),list=add("div","",box);
 let index;
 function show(){
  list.replaceChildren();
  const prefix=q.value.trim().toUpperCase();
  if(!prefix)return;
  index??=signalPeerIndex(menu);
  const matches=index.filter(r=>r.code.startsWith(prefix));
  add("p",matches.length+" matches · showing up to 12. Dates are first and last eligible decisions. Counts include only eligible months.",list);
  for(const r of matches.slice(0,12)){
   const pick=add("button",r.code+" · "+r.count+"/"+r.total+" · "+r.first+" – "+r.last,list);
   pick.type="button";
   pick.onclick=()=>{
    const chosen=field.value.trim().toUpperCase().split(/[\s,]+/).filter(Boolean);
    if(!chosen.includes(r.code))chosen.push(r.code);
    field.value=chosen.join(" ");field.dispatchEvent(new Event("input"));
   };
  }
 }
 q.type="search";q.oninput=show;
 return ()=>{q.value="";list.replaceChildren();};
};
