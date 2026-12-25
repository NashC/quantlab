"use strict";
globalThis.mountLocalReplay=function(root,menus,models){
 root.innerHTML=`<details><summary>Replay ETF strategies · custom costs and targets</summary>
 <p>Load ETF-replay.json once. Compare the 14 archived strategies at your own cost per side. Archived targets stay fixed. Choose Build a signal to generate new targets. These retrospective universes may contain overlapping and leveraged exposures.</p>
 <label>Private discovery file<input type="file" id="localFile" accept=".json" autocomplete="off"></label>
 <button id="localClear" type="button">Clear replay</button>
 <p role="status" id="localStatus"></p>
 <div id="localView" hidden>
 <div id="localGuide"></div><div id="localArchive"></div><div id="localFind"></div><div id="localLibrary"></div>
 <label>Universe<select id="localUniverse"></select></label>
 <label>View<select id="localMode"><option value="cost">Net results at custom cost</option><option value="signal">Build a signal</option><option value="orders">Signal and target history</option><option value="coverage">Monthly coverage</option><option value="risk">Forecast risk and scaling</option></select></label>
 <div id="localSignal" hidden></div>
 <div id="localScope" hidden><label>Optional strategy tickers<input type="text" id="localSubset" maxlength="1200" placeholder="SPY AGG GLD EFA"></label>
 <small>Up to 100 tickers. Rank only dated members of this list. Equal weight uses the same dated subset. Passive controls use the parent universe. Clear the list for full-universe grid tests.</small><div id="localReady"></div></div>
 <div class="grid" id="localPricing">
 <label>Cost per side (bp)<input id="localCost" type="number" required min="0" max="100" step="any" value="5"></label>
 <label>Valuation<select id="localValuation"><option value="strict">Strict</option><option value="marked">Marked</option><option value="loss">Stale exit loss</option></select></label></div>
 <button class="primary" type="button" id="localRun">Recalculate</button>
 <label>Strategy<select id="localModel"></select></label>
 <label>Rebalance calendar<select id="localFill"></select></label>
 <p class="callout" id="localNote"></p>
 <div class="scroll" style="max-height:420px"><table><thead><tr id="localHead"></tr></thead><tbody id="localRows"></tbody></table></div>
 <div hidden id="localExperiments">
 <div id="localCenter"></div><div id="localOverview"></div><div id="localResearch"></div><div id="localLeague"></div><div id="localStudio"></div><div hidden id="localDesk"></div>
 <button type="button" id="localKeep">Save in this browser (unencrypted)</button>
 <button type="button" id="localSave">Download experiment</button>
 <button type="button" id="localPin">Add to comparison</button>
 <label>Verify and reopen an experiment<input id="localRestore" type="file" accept=".json" autocomplete="off"></label>
 <small>Files contain settings and a replay checksum only. Reopening recomputes the targets and daily paths with this dataset. A match does not verify the author.</small>
 <p role="status" id="localMessage"></p><div id="localBatch"></div><div id="localGraph"></div></div>
 <div hidden id="localDetail"></div>
 <div id="localSaved"><div id="localList"></div><div id="localOverlay"></div></div></div></details>`;
 const get=id=>root.querySelector("#local"+id),val=id=>get(id).value;
 for(const [id,values] of [["Universe",menus],["Model",models]])
  for(const [key,label] of Object.entries(values))get(id).add(new Option(label,key));
 const headers={
  cost:["Model","Net CAGR","Max drawdown","Volatility","Annual turnover","End per $10,000","Fees paid","Fee impact on CAGR (bp)","Status"],
  orders:["Ticker","Target","Prior target","Change"],
  coverage:["Rebalance","Screened","Used","Excluded","Share used","Added","Removed"],
  risk:["Model","Target group","Target volatility","Risky allocation","Reserve allocation","Total reserve holdings"]
 };
 headers.signal=headers.cost;
 let pack=null,revision=0,resetGuide;
 const desk=mountSignalDesk(get("Desk"));
 get("Studio").resetDesk=()=>desk(null);
 const ready=mountSignalReadiness(get("Ready"),()=>{
  const base=pack.menus[val("Universe")];
  return {panel:pack.panels[base.period],menu:signalSubset(base,val("Subset")).menu,settings:signals.read()};
 });
 get("Subset").oninput=()=>{empty();ready();get("Note").textContent="Recalculate to apply the ticker list.";};
 const signals=mountSignals(get("Signal"),get("Detail"),()=>{empty();ready();get("Note").textContent="Recalculate to apply the new settings.";});
 let current=null,action=0,keep;
 get("Keep").onclick=async()=>{
  const run=current;
  if(!run)return;
  try{
   const token=action;await keep(run,()=>current===run&&token===action);
   if(current===run&&token===action)get("Message").textContent="Saved in the experiment library above.";
  }catch(e){if(current===run)get("Message").textContent=e.message;}
 };
 const clearCenter=mountSignalCenter(get("Center"),()=>({pack,current}));
 const clearOverview=mountSignalOverview(get("Overview"),()=>({pack,current}),menus,openRun);
 const clearLeague=mountSignalLab(get("League"),()=>({pack,current}),menus,openRun);
 const clearResearch=mountSignalResearch(get("Research"),()=>({pack,current}),openRun);
 const clearBatch=mountSignalBatch(get("Batch"),()=>({pack,current}),openRun);
 const graph=mountSignalChart(get("Graph"));
 const list=mountSignalList(get("List"),openRun,mountSignalChart(get("Overlay")));
 function openRun(r){
  get("Universe").value=r.menu;get("Mode").value="signal";
  get("Valuation").value=r.valuation;get("Cost").value=r.bp;
  const menu=pack.menus[r.menu];
  signals.reset(menu,pack.panels[menu.period]);
  get("Fill").replaceChildren(...Object.keys(menu.counts).sort().map(day=>new Option(day,day)));
  get("Subset").value=r.subset||"";signals.apply(r.settings);render();
  if(current&&r.recipe)get("Studio").restoreRecipe(r.recipe.config);
 }
 get("Pin").onclick=()=>{
  try{list.add(current);get("Message").textContent="Added to the comparison below.";}
  catch(e){get("Message").textContent=e.message;}
 };
 get("Save").onclick=async()=>{
  const id=++action;
  try{
   const record=await signalRecord(current);
   if(id!==action)return;
   downloadSignal(record);get("Message").textContent="Download requested · "+record.check.slice(0,12);
  }catch(e){if(id===action)get("Message").textContent=e.message;}
 };
 get("Restore").onchange=async()=>{
  const file=get("Restore").files[0],id=++action;
  get("Restore").value="";if(!file)return;
  try{
   const r=await verifySignal(file,pack);
   if(id!==action)return;
   openRun(r);
   if(current)get("Message").textContent=current.results[0].reason?"Replay matched · strategy blocked. "+current.results[0].reason:"Replay matched · settings, targets and computed results.";
  }catch(e){if(id===action)get("Message").textContent=e.message;}
 };
 function empty(){
  desk(null);
  get("Studio").restoreRecipe=null;get("Studio").replaceChildren();get("Keep").disabled=true;clearCenter();clearOverview();clearLeague();clearResearch();clearBatch();current=null;action++;graph(null);
  get("Save").disabled=get("Pin").disabled=true;get("Message").textContent="";
  signals.empty();
  get("Head").replaceChildren();get("Rows").replaceChildren();get("Note").textContent="";
 }
 function clear(){
  get("Subset").value="";get("Ready").querySelector("input").value="";get("Ready").querySelector("div").replaceChildren();
  get('Evidence').value='';revision++;pack=null;keep=null;resetGuide?.();resetGuide=null;get("Guide").replaceChildren();get("Archive").replaceChildren();get("Find").replaceChildren();get("Library").replaceChildren();list.clear();signals.reset();empty();get("File").value="";get("View").hidden=true;
  get("Status").textContent="";get("Fill").replaceChildren();get("Cost").value="5";
  for(const id of ["Mode","Universe","Model","Valuation"])get(id).selectedIndex=0;
 }
 function put(...values){
  const row=get("Rows").insertRow();
  for(const v of values)row.insertCell().textContent=v;
 }
 function render(){
  empty();if(!pack)return;
  const mode=val("Mode"),menu=pack.menus[val("Universe")],panel=pack.panels[menu.period];
  get("Pricing").hidden=get("Run").hidden=mode!=="cost"&&mode!=="signal";
  get("Experiments").hidden=get("Saved").hidden=get("Scope").hidden=get("Signal").hidden=mode!=="signal";
  get("Model").parentElement.hidden=mode!=="orders";
  get("Fill").parentElement.hidden=mode==="cost"||mode==="signal";
  get("Rows").closest(".scroll").scrollTop=0;
  const pct=x=>(100*x).toFixed(2)+"%",money=x=>"$"+(10000*x).toFixed(2);
  for(const title of headers[mode]){
   const th=document.createElement("th");th.textContent=title;get("Head").append(th);
  }
  let note;
  try{
   if(mode==="orders")note=inspectTargets(menu,val("Model"),val("Fill"),put,pct);
   if(mode==="coverage")note=inspectCoverage(menu,val("Fill"),put,pct);
   if(mode==="coverage"){
    const index=get("Fill").selectedIndex,selected=get("Rows").rows[index];
    if(selected){selected.style.background="#dff4eb";get("Rows").closest(".scroll").scrollTop=selected.offsetTop-get("Rows").rows[0].offsetTop;}
   }
   if(mode==="risk")note=inspectForecast(menu,val("Fill"),put,pct,k=>models[k]);
   if(mode==="signal"){
    if(!get("Cost").checkValidity())throw Error("Choose a cost between 0 and 100 bp.");
    const start=performance.now(),bp=get("Cost").valueAsNumber;
    ready();
    const scope=signalSubset(menu,val("Subset"));
    const run=signals.run(panel,scope.menu,val("Valuation"),bp);
    run.subset=scope.subset;
    get("Batch").hidden=!!run.subset;
    const {settings,results,count}=run;
    const names=[settings.rule==="momentum"?"Momentum":"Low volatility","Equal universe","SPY"];
    for(const [index,r] of results.entries()){
     if(r.reason)put(names[index],"—","—","—","—","—","—","—",r.reason);
     else put(names[index],pct(r.cagr),pct(-r.drawdown),pct(r.volatility),pct(r.turnover),money(r.nav),money(r.fees),r.drag.toFixed(2),"Available");
    }
    current={...run,menu:val("Universe"),valuation:val("Valuation"),bp};
    get("Keep").disabled=false;mountSignalStudio(get("Studio"),panel,menu,current,desk,()=>{action++;get("Message").textContent="";});
    graph(run.days,results.map((r,i)=>[names[i],r]));
    get("Save").disabled=get("Pin").disabled=false;
    const relative=results[0].reason?"Strategy blocked.":results.slice(1).map((r,i)=>
     (i?"SPY":"Equal universe")+(r.reason?" unavailable":": "+((results[0].cagr-r.cagr)*100).toFixed(2)+" pp")).join(" · ");
    get("Note").textContent=settings.start+" – "+settings.end+" · "+count+" target dates · "+bp+" bp per side · "+(performance.now()-start).toFixed(0)+" ms. Net CAGR advantage · "+relative+". Equal universe uses the same rebalance dates. SPY is held from entry. Signal returns exclude fallback marks. Fee impact compares with the same orders at zero cost.";
    return;
   }
   if(mode==="cost"){
    if(!get("Cost").checkValidity())throw Error("Choose a cost between 0 and 100 bp.");
    const start=performance.now(),bp=get("Cost").valueAsNumber;
    let blocked=0;
    for(const [key,label] of Object.entries(models)){
     const result=replayTargets(panel,menu.targets[key],val("Valuation"),bp);
     if(result.reason){blocked++;put(label,"—","—","—","—","—","—","—",result.reason);}
     else {
      const gross=bp?replayTargets(panel,menu.targets[key],val("Valuation"),0):result;
      put(label,pct(result.cagr),pct(-result.drawdown),pct(result.volatility),pct(result.turnover),money(result.nav),money(result.fees),((result.cagr-gross.cagr)*10000).toFixed(2),"Available");
     }
    }
    note=bp+" bp per side · "+blocked+" blocked · "+(performance.now()-start).toFixed(0)+" ms. Fee impact is net CAGR minus the zero-cost replay. Fees include entry. Annual one-way turnover excludes entry. Marked valuations can use adjusted returns and carry stale prices. Loss writes off stale exits.";
   }
   get("Note").textContent=panel.days[0]+" – "+panel.days.at(-1)+" · "+note;
  }catch(e){empty();get("Note").textContent=e.message;}
 }
 function calendar(){
  const menu=pack.menus[val("Universe")];signals.reset(menu,pack.panels[menu.period]);
  get("Fill").replaceChildren();
  for(const day of Object.keys(pack.menus[val("Universe")].counts).sort())get("Fill").add(new Option(day,day));
  render();
 }
 get("Universe").onchange=calendar;
 for(const id of ["Mode","Model","Valuation","Fill"])get(id).onchange=render;
 get("Cost").oninput=()=>{empty();get("Note").textContent="Recalculate to apply the new cost.";};
 get("Run").onclick=render;
 get("Clear").onclick=clear;
 get("File").onchange=async()=>{
  const file=get("File").files[0];clear();if(!file)return;
  const token=revision,start=performance.now();
  try{
   if(file.size>70000000)throw Error("Choose the original ETF replay file.");
   get("Status").textContent="Checking discovery data…";
   const bytes=await file.arrayBuffer();
   const hash=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),b=>b.toString(16).padStart(2,"0")).join("");
   if(token!==revision)return;
   if(hash!==signalDataHash)throw Error("Use the unchanged ETF-replay.json for this discovery study.");
   pack=JSON.parse(new TextDecoder().decode(bytes));
   get("Status").textContent="Five universes loaded locally in "+((performance.now()-start)/1000).toFixed(2)+" s. Data through December 2020.";
   resetGuide=mountSignalGuide(get("Guide"),pack,menus);
   mountSignalArchive(get("Archive"));
   mountSignalUniverse(get("Find"),pack,menus,key=>{get("Universe").value=key;calendar();});
   keep=mountSignalLibrary(get("Library"),pack,openRun);
   get("View").hidden=false;calendar();
  }catch(e){if(token===revision){clear();get("Status").textContent=e.message;}}
 };
};
