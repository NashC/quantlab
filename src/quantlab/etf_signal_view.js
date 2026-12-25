"use strict";
globalThis.mountSignals=function(form,detail,invalidate){
 form.innerHTML=`<div class="grid">
 <label>Ranking<select id="sigRule"><option value="momentum">Momentum</option><option value="volatility">Lowest volatility</option></select></label>
 <label>Rebalance<select id="sigFreq"><option value="monthly">Monthly</option><option value="quarterly">Quarterly</option></select></label>
 <label>Lookback (sessions)<input id="sigLook" type="number" min="2" max="252" value="252"></label>
 <label>Skip recent sessions<input id="sigSkip" type="number" min="0" max="251" value="21"></label>
 <label>Positions<input id="sigCount" type="number" min="1" max="100" value="3"></label>
 <label>Extra ranks to retain<input id="sigBuffer" type="number" min="0" max="100" value="0"></label>
 <label>First fill<select id="sigStart"></select></label>
 <label>Last close<select id="sigEnd"></select></label></div>
 <p>Ranks use only the prior closes of the archived eligible universe. Momentum skips sessions within the lookback. A buffer of 2 lets an existing top-3 position stay through rank 5. All targets are equally weighted. The first selection starts without incumbents.</p>`;
 detail.innerHTML=`<label>Inspect a planned fill<select id="sigInspect"></select></label>
 <p id="sigNote"></p><div class="scroll"><table><thead><tr><th>ETF</th><th>Rank</th><th id="sigMetric"></th><th>Weight</th><th>Prior target</th></tr></thead><tbody id="sigRows"></tbody></table></div>`;
 const el=id=>document.getElementById("sig"+id);
 let decisions=[],calendar=[],days=[];
 function empty(){
  detail.hidden=true;decisions=[];
  el("Inspect").replaceChildren();el("Rows").replaceChildren();el("Note").textContent="";
 }
 function ends(){
  const previous=el("End").value;
  el("End").replaceChildren();
  for(let i=0;i<days.length;i++)if(days[i]>el("Start").value&&
    (i===days.length-1||days[i].slice(0,7)!==days[i+1].slice(0,7)))
   el("End").add(new Option(days[i],days[i]));
  el("End").value=previous>el("Start").value?previous:days.at(-1);
 }
 function dates(){
  const prior=el("Start").value,quarter=el("Freq").value==="quarterly";
  el("Start").replaceChildren();
  for(const d of calendar)if(d<days.at(-1)&&days.indexOf(d)>=el("Look").valueAsNumber&&(!quarter||["01","04","07","10"].includes(d.slice(5,7))))
   el("Start").add(new Option(d,d));
  if(prior){
   const next=[...el("Start").options].find(o=>o.value>=prior);
   if(next)el("Start").value=next.value;
   else el("Start").selectedIndex=el("Start").options.length-1;
  }
  ends();
 }
 function reset(menu,panel){
  empty();calendar=menu?Object.keys(menu.counts).sort():[];days=panel?.days||[];
  el("Start").replaceChildren();el("End").replaceChildren();
  if(!menu){
   el("Look").value="252";el("Skip").value="21";el("Buffer").value="0";
   el("Rule").value="momentum";el("Freq").value="monthly";el("Skip").parentNode.hidden=false;
   return;
  }
  el("Count").value=menu.counts[calendar[0]][1]===9?3:10;
  dates();

 }
 form.oninput=e=>{
  if(e.target===el("Rule"))el("Skip").parentNode.hidden=el("Rule").value==="volatility";
  if(e.target===el("Start"))ends();
  if(e.target===el("Freq")||(e.target===el("Look")&&el("Look").valueAsNumber>=2&&el("Look").checkValidity()))dates();
  invalidate();
 };
 function inspect(){
  const d=decisions[el("Inspect").selectedIndex];
  if(!d)return;
  el("Note").textContent="Signal "+d.signal+" · Planned fill "+d.fill+" · "+d.valid+" of "+d.eligible+" eligible symbols scored. Targets are shown even if the valuation blocks the run.";
  el("Rows").replaceChildren();
  for(const r of d.selected){
   const tr=el("Rows").insertRow();
   for(const value of [r.code,r.rank,(100*r.score).toFixed(2)+"%",(100/d.selected.length).toFixed(2)+"%",r.held?(r.rank>d.selected.length?"Buffer retained":"Retained"):"New"])
    tr.insertCell().textContent=value;
  }
 }
 el("Inspect").onchange=inspect;
 function read(){
  return {rule:el("Rule").value,frequency:el("Freq").value,lookback:el("Look").valueAsNumber,
   skip:el("Rule").value==="momentum"?el("Skip").valueAsNumber:0,count:el("Count").valueAsNumber,buffer:el("Buffer").valueAsNumber,
   start:el("Start").value,end:el("End").value};
 }
 function run(panel,menu,valuation,bp){
  const settings=read();
  const plan=signalTargets(panel,menu,settings);
  const results=compareSignals(panel,plan,valuation,bp);
  decisions=plan.decisions;
  for(const d of decisions)el("Inspect").add(new Option(d.fill,d.fill));
  el("Metric").textContent=settings.rule==="momentum"?"Momentum":"Annualized volatility";
  inspect();detail.hidden=false;
  return {settings,results,count:decisions.length,targets:plan.targets,days:panel.days.slice(plan.from,plan.to+1)};
 }
 function apply(s){
  for(const [id,v] of Object.entries({Rule:s.rule,Freq:s.frequency,Look:s.lookback,Skip:s.skip,Count:s.count,Buffer:s.buffer}))el(id).value=v;
  el("Skip").parentNode.hidden=s.rule==="volatility";
  dates();el("Start").value=s.start;ends();el("End").value=s.end;
 }
 return {empty,reset,run,apply,read};
};
