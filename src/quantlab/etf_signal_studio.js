"use strict";
globalThis.mountSignalStudio=function(root,panel,menu,run,desk,changed){
 root.innerHTML='<details><summary>Portfolio workspace · compare this signal</summary><p>Minimum variance uses 252 prior sessions and 20% correlation shrinkage. The cap applies to the optimized sleeve only. The remaining allocation follows 60/40 SPY/AGG. Risk shares include diversification effects and may be negative.</p><div class="grid"><label>Sleeve cap (%)<input type="number" min="25" max="100" value="40"></label><label>Optimized share (%)<input type="number" min="0" max="100" value="50"></label><label>Custom weights (%)<input type="text" maxlength="300" placeholder="SPY=60 AGG=30 CASH=10"></label></div><p>Also replay any open holdings snapshot at its original weights on every scheduled fill. Cash earns zero. Only the typed basket and optimized settings are included with the signal when you check the box and compare. Imported holdings stay in this tab.</p><label><input type="checkbox">Include portfolio in saves</label><button type="button">Compare matched accounts</button><div role="status"></div></details>';
 const out=root.querySelector("[role=status]"),fields=[...root.querySelectorAll("input")];
 const [cap,blend,custom,include]=fields;
 const clear=()=>{desk(null);delete run.recipe;run.recipePending=include.checked;out.replaceChildren();changed();};
 fields.forEach(f=>f.oninput=clear);
 root.restoreRecipe=cfg=>{
  cap.value=cfg.cap*100;blend.value=cfg.blend*100;custom.value=cfg.custom;include.checked=true;
  root.querySelector("details").open=true;root.querySelector("button").click();
 };
 root.querySelector("button").onclick=()=>{
  clear();
  const line=t=>{const p=document.createElement("p");p.textContent=t;out.append(p);};
  const pct=x=>(100*x).toFixed(2)+"%";
  const comparisons=[];
  const show=(name,r)=>{
   if(name!=="SPY"&&name!=="Current signal"&&!name.startsWith("Cap "))comparisons.push([name,r]);
   line(name+" · "+(r.reason||("Net CAGR "+pct(r.cagr)+" · drawdown "+pct(-r.drawdown)+" · annual turnover "+pct(r.turnover)+" · fees per $10k $"+(r.fees*10000).toFixed(2))));
  };
  const {days,targets,valuation,bp,settings}=run,from=panel.days.indexOf(days[0]);
  const replay=orders=>{
   const path=[],net=replayTargets({days,columns:panel.columns,offset:from},orders,valuation,bp,path);
   return {...net,path};
  };
  line([days[0],days.at(-1),settings.frequency,valuation,bp+" bp per side"].join(" · "));
  show("Current signal",run.results[0]);show("SPY",run.results[2]);
  for(const row of signalPassive(panel,menu,{from,to:from+days.length-1,targets}))
   show(row.name,row.reason?row:replay(row.orders));
  const cfg={cap:cap.valueAsNumber/100,blend:blend.valueAsNumber/100,custom:custom.value.trim()};
  function basket(name,weights){
   const path=[];
   try{show(name,{...signalBasket(panel,menu,run,weights,path),path});}
   catch(e){show(name,{reason:e.message});}
  }
  if(root.snapshot){
   const {as_of,weights}=root.snapshot;
   line("Hypothetical holdings as of "+as_of+(as_of>days[0]?" · Later snapshot introduces hindsight bias.":""));
   basket("Snapshot weights",weights);
  }
  if(cfg.custom)try{basket("Custom weights",signalCustom(cfg.custom));}catch(e){show("Custom weights",{reason:e.message});}
  try{
   const {orders,last}=signalFunded(panel,menu,run,cfg.cap,cfg.blend);
   const funded=replay(orders);
   show("Funded blend",funded);
   if(funded.reason)return;
   if(include.checked){
    try{run.recipe=signalRecipe(panel,menu,run,cfg);run.recipePending=false;line("Portfolio included in saves.");}
    catch(e){line("Cannot save portfolio · "+e.message);}
   }
   line("Last target shocks · hypothetical, before costs · SPY / AGG / GLD / EFA");
   for(const s of signalShocks(orders))line(s.name+" ("+s.shock.map(pct).join(" / ")+") · blend "+pct(s.change)+" · 60/40 "+pct(s.base)+" · difference "+((s.change-s.base)*100).toFixed(2)+" pp");
   if(last)for(const r of signalSensitivity(panel,menu,run,cfg.cap,cfg.blend))show("Cap "+pct(r.limit),r.net);
   if(!last)return line("0% optimized · identical to the 60/40 control. No risk estimate required.");
   line("Last target "+last.fill+" using data through "+last.signal);
   last.codes.forEach((k,i)=>line(k+" · sleeve "+pct(last.sleeve[i])+" · funded "+pct(last.weights[i])+" · risk share "+pct(last.risk[i])));
  }catch(e){line("Blend unavailable · "+e.message);}
  finally{desk(run,comparisons);}
 };
};
