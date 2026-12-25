"use strict";
globalThis.mountSignalLab=function(root,context,labels,openRun){
 root.innerHTML='<details><summary>Weighting and robustness leaderboard</summary><p>Compare equal weighting, inverse volatility and your blend on the active selection. Each method uses the same ranked tickers for its rule. Results are exploratory.</p><div class="grid"><label>Inverse volatility share (%)<input type="number" min="0" max="100" value="50" step="any"></label><label>Risk window (sessions)<input type="number" min="2" max="252" value="63"></label><label>Minimum variance cap (%)<input type="number" value="60" min="0.01" max="100" step="any"></label></div><button type="button">Compare weighting methods</button><label>Restore weighting report<input type="file" accept=".json"></label><small>Reports contain the signal, weighting settings and results. Imported holdings and separately typed portfolio baskets stay out. Restoring replaces the active signal.</small><p role="status"></p><div class="output"></div></details>';
 const [fraction,window,cap,file]=root.querySelectorAll("input"),button=root.querySelector("button"),out=root.querySelector(".output"),note=root.querySelector("[role=status]");
 let generation=0;
 function clear(){generation++;button.disabled=false;note.textContent="";out.replaceChildren();}
 fraction.oninput=window.oninput=cap.oninput=clear;
 const pct=x=>Number.isFinite(x)?(x*100).toFixed(2)+"%":"—",pp=x=>Number.isFinite(x)?(x*100).toFixed(2):"—";
 function add(tag,value,parent=out){
  const item=document.createElement(tag);item.textContent=value;parent.append(item);return item;
 }
 function table(headers,parent=out){
  const wrap=add("div","",parent);wrap.className="scroll";
  const t=add("table","",wrap),h=t.createTHead().insertRow(),body=t.createTBody();
  headers.forEach(v=>add("th",v,h));
  return data=>{const row=body.insertRow();data.forEach(v=>row.insertCell().textContent=v);};
 }
 file.onchange=async()=>{
  const f=file.files[0];file.value="";
  if(!f)return;
  clear();const id=generation;
  try{
   if(f.size>1000000)throw Error("Choose a weighting report below 1 MB.");
   const memo=JSON.parse(await f.text());
   if(!memo?.report||await signalMemoCheck(memo.report)!==memo.check)throw Error("Report checksum mismatch.");
   if(id!==generation)return;
   const {run,profile}=await signalProfileRead(memo.report.recipe,context().pack);
   if(id!==generation)return;
   await compare(memo.check,{run,profile});
  }catch(e){if(id===generation)note.textContent=e.message;}
 };
 button.onclick=()=>compare();
 async function compare(expected,restore){
  clear();
  const {pack,current}=context(),run=restore?.run||current,id=generation;
  if(!run){note.textContent="Recalculate the signal first.";return;}
  if(!restore&&(!cap.value||!cap.checkValidity())){note.textContent="Choose a cap from 0.01 to 100%.";return;}
  if(!restore&&(!fraction.value||!window.value||!fraction.checkValidity()||!window.checkValidity())){
   note.textContent="Choose a 0–100% share and a whole risk window of 2–252 sessions.";return;
  }
  const pause=async()=>{await new Promise(resolve=>setTimeout(resolve,0));if(generation!==id)throw Error("Cancelled");};
  const start=performance.now();
  button.disabled=true;
  try{
   note.textContent="Testing weighting and lookback changes…";
   const base=pack.menus[run.menu],panel=pack.panels[base.period],menu=signalSubset(base,run.subset||"").menu;
   const profile=restore?.profile||signalProfile({share:fraction.valueAsNumber/100,window:window.valueAsNumber,cap:cap.valueAsNumber/100});
   const risk=profile.window,s=run.settings;
   const rows=await signalLeague(panel,menu,run,profile.share,risk,pause);
   if(id!==generation)return;
   note.textContent="Checking other cached universes…";
   const coverage=await signalReach(pack,run,pause);
   if(id!==generation)return;
   note.textContent="Checking strict historical years and optimizing selected positions…";

   const [years,minimum]=await Promise.all([signalQualifyYears(pack,run,pause),signalMinAccount(panel,run,profile,pause)]);
   if(id!==generation)return;
   const memo=await signalMemo(run,profile,rows,coverage,years,minimum);
   if(id!==generation)return;
   if(expected&&memo.check!==expected)throw Error("Recomputed weighting results differ from the report.");
   if(restore){
    openRun(run);
    fraction.value=profile.share*100;window.value=profile.window;cap.value=profile.cap*100;
   }
   const save=add("button","Download weighting report");save.type="button";save.onclick=()=>downloadSignalMemo(memo);
   add("h4","Matched strategy leaderboard");
   add("p",[signalScope(run),s.start+" – "+s.end,s.frequency,s.count+" positions",s.lookback+" sessions","momentum skip "+s.skip,"buffer "+s.buffer,run.valuation,run.bp+" bp per side",risk+" risk sessions"].join(" · "));
   add("p","Rank uses the lowest net CAGR difference versus SPY across the active lookback and valid ±21-session neighbors, at the selected fee and 10 bp more (up to 100 bp). Incomplete comparisons are unranked. This is a sensitivity test on the same historical sample.");
   const top=table(["Rank","Rule","Inverse share","Net CAGR","Drawdown","Turnover","Worst vs SPY (pp)","Worst case","Status"]);
   const detail=add("details","");add("summary","Inspect every sensitivity case",detail);
   const item=table(["Rule","Inverse share","Lookback","Cost (bp)","Net CAGR","vs SPY (pp)"],detail);
   for(const r of rows){
    const name=r.settings.rule==="volatility"?"Low volatility":"Momentum";
    top([r.rank??"—",name,pct(r.share),pct(r.net?.cagr),pct(-r.net?.drawdown),pct(r.net?.turnover),pp(r.floor),r.worst?r.worst.lookback+' sessions at '+r.worst.cost+' bp':'—',r.reason||r.cases.length+" cases"]);
    for(const c of r.cases)item([name,pct(r.share),c.lookback,c.cost??"—",c.reason||pct(c.net?.cagr),pp(c.edge)]);
   }
   add("h4","Capped minimum variance");
   add("p","Same active rule and selections, long only. Risk uses "+risk+" prior sessions and 20% correlation shrinkage. Target cap "+pct(profile.cap)+". Separate from the sensitivity ranks.");
   if(minimum.reason)add("p","Unavailable · "+minimum.reason);
   else{
    add("p","Net CAGR "+pct(minimum.net.cagr)+" · drawdown "+pct(-minimum.net.drawdown)+" · peak target "+pct(minimum.peak)+" · turnover "+pct(minimum.net.turnover)+" · fees per $10k $"+(10000*minimum.net.fees).toFixed(2));
    const [date,[signal,weights]]=minimum.last;
    add("p","Last target "+date+" using "+signal+" · "+Object.entries(weights).map(([k,v])=>k+" "+pct(v)).join(" · "));
   }
   const annual=add("details","");
   add("summary",years.filter(r=>r.strict).length+" of "+years.length+" universe-years passed strict replay",annual);
   add("p","Annual resets, full parent universes, equal sizing of the active rule. Passing checks the selected holdings under strict pricing only. This is not total-return or historical membership authorization.",annual);
   const yearly=table(["Universe","Year","Fills","Fewest scores","Selected","Strict replay"],annual);
   for(const y of years)yearly([labels[y.key],y.year,y.fills??"—",y.min??"—",y.selected??"—",y.reason||"Passed"]);
   add("h4","Other universes on these dates");
   add("p","Separate equal-weight replays of the active "+s.rule+" rule on each full universe. Your optional list is excluded here. Distinct members are counted across dates, never assumed present throughout. The exposure exclusion is retrospective.");
   const universe=table(["Universe","Distinct members","Fills","Scored per fill","Ever selected","Net CAGR or blocker"]);
   for(const c of coverage)universe([labels[c.key],c.members??"—",c.fills??"—",c.min==null?"—":c.min+" – "+c.max,c.selected??"—",c.reason||pct(c.net?.cagr)]);
   note.textContent=(expected?"Weighting replay matched · ":"")+rows.filter(r=>r.rank).length+" of "+rows.length+" ranked · "+coverage.filter(c=>!c.reason).length+" of "+coverage.length+" full universes replayed · "+Math.round(performance.now()-start)+" ms.";
  }catch(e){if(id===generation){out.replaceChildren();note.textContent=e.message;}}
  finally{if(id===generation)button.disabled=false;}
 };
 return clear;
};
