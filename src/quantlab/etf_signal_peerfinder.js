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
  const active=byCode.get(code),seen=new Set(active);
  const gaps=dates.filter(d=>d>active[0]&&d<active.at(-1)&&!seen.has(d));
  return {code,first:active[0],last:active.at(-1),count:active.length,total:dates.length,gaps};
 });
};
globalThis.mountPeerFinder=function(box,menu,field,add){
 const label=add("label","Find an ETF by ticker",box),q=add("input","",label),list=add("div","",box);
 const date=add("select","",add("label","Eligible at decision",box));
 date.add(new Option("Any month",""));
 for(const d of Object.keys(menu.targets.equal).sort())date.add(new Option(d,d));
 box.append(list);
 let index;
 function show(offset=0){
  list.replaceChildren();
  const prefix=q.value.trim().toUpperCase();
  if(!prefix&&!date.value)return;
  index??=signalPeerIndex(menu);
  const matches=signalPeerMonth(index,menu,prefix,date.value);
  add("p",matches.length?"Showing "+(offset+1)+"–"+Math.min(offset+12,matches.length)+" of "+matches.length+". Dates show first and last eligibility.":"No matches for this filter.",list);
  for(const [name,to] of [["Previous matches",offset-12],["Next matches",offset+12]]){
   if(to<0||to>=matches.length)continue;
   const nav=add("button",name,list);nav.type="button";nav.onclick=()=>show(to);
  }
  for(const r of matches.slice(offset,offset+12)){
   const pick=add("button",r.code+" · "+r.count+"/"+r.total+" · "+r.first+" – "+r.last,list);
   if(r.gaps.length)add('p',r.code+' · missing inside this span · '+r.gaps.join(', '),list);
   pick.type="button";
   pick.onclick=()=>{
    const chosen=field.value.trim().toUpperCase().split(/[\s,]+/).filter(Boolean);
    if(chosen.includes(r.code))return;
    if(chosen.length>=100||chosen.concat(r.code).join(" ").length>1200){
     add("p","Basket full. Remove a ticker before adding another.",list);return;
    }
    chosen.push(r.code);
    field.value=chosen.join(" ");field.dispatchEvent(new Event("input"));
   };
  }
 }
 date.onchange=()=>show();q.type="search";q.oninput=()=>show();
 return ()=>{date.value="";q.value="";list.replaceChildren();};
};
