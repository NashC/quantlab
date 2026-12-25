"use strict";
globalThis.mountSignalOverview=function(root,context,labels,openRun){
 root.innerHTML='<details><summary>Portfolio research dashboard</summary><p>Blend momentum with low volatility. Each rule uses the active position count and retention buffer. Overlapping positions combine before trading costs. Momentum uses the active skip, zero when starting from low volatility.</p><label>Momentum share (%)<input type="number" min="0" max="100" step="any" value="50"></label><label>Volatility target (%)<input type="number" min="0.01" max="100" step="any" value="10"></label><label>ETF cap (%)<input type="number" min="0.01" max="100" step="any" value="35"></label><button type="button">Run portfolio dashboard</button><label>Restore portfolio blend<input type="file" accept=".json"></label><small>Reports contain the signal, blend, limits and results. Imported holdings are excluded. A matched replay restores this signal.</small><p role="status"></p><div class="output"></div><div class="chart" hidden></div></details>';
 const [input,limit,cap,file]=root.querySelectorAll("input"),button=root.querySelector("button"),note=root.querySelector("p[role]"),out=root.querySelector(".output");
 const chart=mountSignalChart(root.querySelector(".chart"));
 let generation=0;
 function clear(){generation++;button.disabled=false;chart(null);out.replaceChildren();note.textContent="";}
 input.oninput=cap.oninput=limit.oninput=clear;
 const pct=v=>Number.isFinite(v)?(100*v).toFixed(2)+"%":"—";
 const edge=(a,b)=>Number.isFinite(a?.cagr-b?.cagr)?((a.cagr-b.cagr)*100).toFixed(2):"—";
 function add(tag,t,parent=out){const n=document.createElement(tag);n.textContent=t;parent.append(n);return n;}
 function table(cols,parent=out){
  const box=add("div","",parent);box.className="scroll";
  const t=add("table","",box),h=t.createTHead().insertRow(),body=t.createTBody();
  cols.forEach(v=>add("th",v,h));
  return values=>{const tr=body.insertRow();values.forEach(v=>tr.insertCell().textContent=v);};
 }
 file.onchange=async()=>{
  const f=file.files[0];file.value="";if(!f)return;
  clear();const id=generation;
  try{
   const restored=await readBlendReport(f,context().pack);
   if(generation===id)await calculate(restored);
  }catch(e){if(generation===id)note.textContent=e.message;}
 };
 button.onclick=()=>calculate();
 async function calculate(restored){
  clear();const id=generation,{pack,current}=context(),run=restored?.run||current;
  const share=restored?.config.share??input.valueAsNumber/100;
  if(!run||!Number.isFinite(share)||share<0||share>1){note.textContent="Recalculate the signal and enter 0–100%.";return;}
  const pause=async()=>{await new Promise(resolve=>setTimeout(resolve,0));if(id!==generation)throw Error("Cancelled");};
  button.disabled=true;note.textContent="Running matched portfolios and strict history checks…";
  try{
   const config=restored?.config||signalBlendConfig({share,limit:limit.valueAsNumber/100,cap:cap.valueAsNumber/100});
   const base=pack.menus[run.menu],panel=pack.panels[base.period],menu=signalSubset(base,run.subset||"").menu,s=run.settings;
   const plans=signalSleeves(panel,menu,s);
   const results=signalBlendNet(panel,plans,share,run,true);
   const [net,equal,spy]=results;
   const [tests,history]=await Promise.all([signalBlendValidation(panel,menu,run,share,pause),signalBlendHistory(pack,run,share,pause)]);
   if(id!==generation)return;
   const accounts=[["Fixed blend",net],["Momentum",signalBlendNet(panel,plans,1,run,true)[0]],["Low volatility",signalBlendNet(panel,plans,0,run,true)[0]],["SPY",spy||run.results[2]],["Equal universe",equal||run.results[1]]];
   const carry=signalCarry(panel,menu,run,tests,share);
   const attribution=carry.reason?null:signalBreakdown(panel,carry,run.valuation);
   const risk=carry.reason?null:signalGuard(panel,carry,run,config.limit,config.cap);
   const report=await signalBlendReport(run,config,accounts,tests,history,carry,attribution,risk,restored?.version);
   if(id!==generation)return;
   if(restored){
    if(restored.check!==report.check)throw Error("Recomputed portfolio differs from the report.");
    openRun(run);
    input.value=share*100;limit.value=config.limit*100;cap.value=config.cap*100;
   }
   const save=add("button","Download portfolio blend");save.type="button";save.onclick=()=>downloadSignalMemo(report);
   add("h4","Fixed portfolios");
   add("p",[signalScope(run),s.start+" – "+s.end,pct(share)+" momentum",s.count+" positions per rule","buffer "+s.buffer,"momentum skip "+s.skip,s.lookback+" sessions",s.frequency,run.bp+" bp per side",run.valuation].join(" · "));
   const line=table(["Portfolio","Net CAGR","Drawdown","Turnover","Fees per $10k","End per $10k"]);
   for(const [name,r] of accounts)line([name,r.reason||pct(r.cagr),pct(-r.drawdown),pct(r.turnover),r.reason?"—":(10000*r.fees).toFixed(2),r.reason?"—":(10000*r.nav).toFixed(2)]);
   add("h4","Chronological validation");
   add("p","Each 24-month training period chooses among 0%, 25%, 50%, 75% and 100% momentum by net CAGR, then lower drawdown and lower momentum share. All five must pass. The next 12 months restart with entry costs. Only complete test years appear. This retrospective exercise leaves the historical holdout closed.");
   if(!tests.length)add("p","Choose at least 36 months.");
   const annual=table(["Train","Test","Momentum","Training CAGR","Training lead (pp)","Test CAGR","Drawdown","vs fixed (pp)","vs SPY (pp)"]);
   for(const t of tests){
    const [a,,b,f]=t.results||[];
    annual([t.train+" – "+t.cut,t.test+" – "+t.last,pct(t.weight),pct(t.score),Number.isFinite(t.margin)?(100*t.margin).toFixed(2):"—",t.reason||pct(a?.cagr),pct(-a?.drawdown),f?.reason||edge(a,f),b?.reason||edge(a,b)]);
   }
   if(tests.length){
    const last=tests.at(-1).last,tail=run.days.filter((d,i)=>d>last&&d.slice(0,7)!==run.days[i-1].slice(0,7)).length;
    if(tail)add("p",tail+" trailing months excluded from annual tests.");
   }
   const detail=add("details","");add("summary","Inspect three-year coverage",detail);
   add("p","Overlapping windows reset each January on each full parent universe, using the fixed blend and strict marks. The optional ticker list does not apply. These are dependent exploratory observations.",detail);
   const hist=table(["Universe","Window","CAGR or blocker","Drawdown"],detail);
   for(const h of history)hist([labels[h.key],h.year+"–"+(h.year+2),h.reason||pct(h.net.cagr),pct(-h.net?.drawdown)]);
   add("h4","Continuous walk-forward accounts");
   if(carry.reason)add("p",carry.reason);
   else{
    add("p",carry.start+" – "+carry.end+" · Portfolio holdings carry across test years. Each annual ranking restarts without incumbents. Fees apply only to actual net trades.");
    const account=table(["Account","Net CAGR","Drawdown","Volatility","Turnover","Fees per $10k","End per $10k"]);
    const dollars=x=>(10000*x).toFixed(2);
    const display=(name,r)=>account([name,r.reason||pct(r.cagr),pct(-r.drawdown),pct(r.volatility),pct(r.turnover),r.reason?"—":dollars(r.fees),r.reason?"—":dollars(r.nav)]);
    carry.accounts.forEach((r,i)=>display(["Selected","Fixed","Equal universe","SPY"][i],r));
    display("Selected with limits",risk.net||risk);
    add("p","The limited account clips each ETF to "+pct(config.cap)+" and scales down toward "+pct(config.limit)+" annual volatility using 63 prior sessions. Cash earns zero. Realized volatility may exceed the target.");
    if(!risk.reason)add("p",risk.scaled+" of "+risk.fills+" fills reduced · "+risk.capped+" capped · "+risk.volScaled+" volatility reductions (can overlap) · average target cash "+pct(risk.meanCash)+" · largest ETF target "+pct(risk.peak));
    const a=add("details","");add("summary","Selected account attribution per $10,000",a);
    add("p","Gross change $"+dollars(attribution.gross)+" · fees $"+dollars(attribution.fees)+" · net change $"+dollars(attribution.net)+". Contributions use holdings before each trade. Values round separately.",a);
    const worst=attribution.monthly.reduce((a,b)=>a.net<=b.net?a:b);
    add("p","Largest monthly dollar loss or smallest gain · "+worst.month+" · $"+dollars(worst.net)+" net",a);
    const fund=table(["ETF","Gross contribution ($)"],a);
    for(const [k,v] of attribution.funds)fund([k,dollars(v)]);
   }
   add("h4","Fixed portfolio paths");
   chart(run.days,accounts.slice(0,4));
   note.textContent=(restored?"Blend replay matched · ":"")+tests.filter(t=>!t.reason).length+" of "+tests.length+" annual tests replayed · "+history.filter(h=>h.net).length+" of "+history.length+" strict windows replayed.";
  }catch(e){if(generation===id)note.textContent=e.message;}
  finally{if(generation===id)button.disabled=false;}
 };
 return clear;
};
