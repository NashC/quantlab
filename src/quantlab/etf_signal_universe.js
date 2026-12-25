"use strict";
globalThis.signalEligibility=function(panel,menu,k,start,end){
 const a=panel.days.indexOf(start),b=panel.days.indexOf(end);
 if(a<0||b<a||end>"2020-12-31")throw Error("Choose an available discovery window.");
 let gaps=0,excluded=0,checks=0,first="";
 for(let i=a;i<=b;i++){
  const day=panel.days[i],r=panel.columns[k]?.[i];
  if(!Number.isFinite(r)||r<=-1){gaps++;first||=day+" incomplete return";}
  if(!i||day.slice(0,7)!==panel.days[i-1].slice(0,7)){
   checks++;
   const item=menu.targets.equal[day];
   if(!item||!(i?item[0]===panel.days[i-1]:item[0]<day)||!(item[1][k]>0)){excluded++;first||=day+" missing membership";}
  }
 }
 return {gaps,excluded,checks,first};
};
globalThis.mountSignalUniverse=function(root,pack,labels,choose){
 root.innerHTML='<details><summary>Find an ETF across cached universes</summary><label>ETF ticker<input type="search" maxlength="24" list="sigTickers"></label><datalist id="sigTickers"></datalist><p>Full-window strict returns and monthly membership. Selecting a universe leaves its dated constituents intact. This check does not grant historical authorization.</p><div role="status"></div></details>';
 const field=root.querySelector("input"),out=root.querySelector("div"),list=root.querySelector("datalist");
 for(const k of [...new Set(Object.values(pack.panels).flatMap(p=>Object.keys(p.columns)))].sort())list.append(new Option(k,k));
 field.oninput=()=>{
  out.replaceChildren();
  const k=field.value.trim().toUpperCase();
  if(!k)return;
  for(const [key,m] of Object.entries(pack.menus)){
   const p=pack.panels[m.period],start=Object.keys(m.counts).sort()[0],end=p.days.at(-1);
   const b=document.createElement("button");b.type="button";
   b.textContent=labels[key]+" · "+start+" – "+end+" · ";
   if(!Object.hasOwn(p.columns,k)){b.textContent+="No series";b.disabled=true;}
   else{
    const r=signalEligibility(p,m,k,start,end);
    b.disabled=!!r.first;
    b.textContent+=r.first?r.first+" · "+r.gaps+" gaps · "+r.excluded+" excluded months":"Eligible · "+r.checks+" monthly checks";
   }
   b.onclick=()=>choose(key);out.append(b);
  }
 };
};
