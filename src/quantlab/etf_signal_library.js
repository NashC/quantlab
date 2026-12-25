"use strict";
globalThis.mountSignalLibrary=function(root,pack,openRun){
 const key="quantlab.signal.library.v1";
 root.innerHTML='<details><summary>Experiment library</summary><p>Settings and replay checks stay in this browser profile, unencrypted. Clear replay leaves saved entries here. Rankings use net CAGR within matching samples only.</p><button type="button">Verify saved runs</button><div role="status"></div></details>';
 const out=root.querySelector("div");
 const read=()=>{
  const records=JSON.parse(localStorage.getItem(key)||"[]");
  if(!Array.isArray(records)||records.length>30)throw Error("Invalid library.");
  return records;
 };
 let revision=0;
 async function refresh(){
  const token=++revision;
  out.textContent="Checking saved runs…";
  try{
   const records=read(),groups=new Map(),blocked=[];
   for(const [i,r] of records.entries()){
    if(token!==revision||!root.contains(out))return;
    try{
     const run=await verifySignal(new Blob([JSON.stringify(r)]),pack);
     const {menu,bp,valuation,settings:s,results:[net]}=run;
     const group=[run.recipe?"Funded blend":"Signal",signalScope(run),s.start,s.end,s.frequency,bp+" bp",valuation].join(" · ");
     const row={i,run,net:run.recipe?.net||net,label:[s.rule,s.lookback+" sessions","skip "+s.skip,"hold "+s.count,"buffer "+s.buffer].join(" · ")};
     if(run.recipe){
      const cfg=run.recipe.config;
      row.label+=" · cap "+cfg.cap*100+"% · blend "+cfg.blend*100+"% "+cfg.custom;
      if(run.recipe.basket)row.label+=" · custom CAGR "+(100*run.recipe.basket.cagr).toFixed(2)+"%";
     }
     if(row.net.reason)blocked.push({...row,label:group+" · "+row.label+" · "+row.net.reason});
     else{if(!groups.has(group))groups.set(group,[]);groups.get(group).push(row);}
    }catch(e){blocked.push({i,label:"Unverified · "+e.message});}
   }
   if(token!==revision||!root.contains(out))return;
   out.textContent=records.length?"":"No saved experiments.";
   function display({i,run,label,net},rank){
    const p=document.createElement("p");out.append(p);
    p.textContent=(rank?rank+". ":"")+label+(net&&!net.reason?" · ranked account CAGR "+(100*net.cagr).toFixed(2)+"% · drawdown "+(-100*net.drawdown).toFixed(2)+"%":"");
    const button=(title,fn)=>{const b=document.createElement("button");b.type="button";b.textContent=title;b.onclick=fn;p.append(b);};
    if(run)button("Reopen",()=>{
     try{
      if(JSON.stringify(read())!==JSON.stringify(records))return void refresh();
      openRun(run);
     }catch(e){out.textContent=e.message;}
    });
    button("Remove",()=>{
     try{
      if(JSON.stringify(read())!==JSON.stringify(records))return void refresh();
      localStorage.setItem(key,JSON.stringify(records.filter((_,j)=>i!==j)));refresh();
     }catch(e){out.textContent=e.message;}
    });
   }
   for(const [group,items] of groups){
    const h=document.createElement("h4");h.textContent=group;out.append(h);
    items.sort((a,b)=>b.net.cagr-a.net.cagr).forEach((row,i)=>display(row,items.length>1?i+1:null));
   }
   blocked.forEach(r=>display(r,null));
  }catch(e){out.textContent=e.message;}
 }
 root.querySelector("button").onclick=refresh;
 root.querySelector("details").ontoggle=e=>{if(e.target.open)refresh();};
 return async(run,valid)=>{
  const record=await signalRecord(run);
  if(!valid())return;
  const records=read();
  if(!records.some(r=>JSON.stringify(r)===JSON.stringify(record))){
   if(records.length>=30)throw Error("Remove a saved run first. Library limit is 30.");
   localStorage.setItem(key,JSON.stringify([...records,record]));
  }
  const details=root.querySelector("details");
  if(details.open)await refresh();
  else details.open=true;
 };
};
