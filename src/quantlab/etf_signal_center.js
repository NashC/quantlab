"use strict";
globalThis.mountSignalCenter=function(root,context){
 root.innerHTML='<details><summary>Research command center</summary><p>Analyze the active signal and its dated universe. These checks use discovery data and leave the reserved period closed.</p><label>Simulation block (sessions)<input type="number" min="2" max="126" value="21"></label><button type="button">Run research checks</button><p role="status"></p><div class="output"></div></details>';
 const input=root.querySelector("input"),button=root.querySelector("button"),out=root.querySelector(".output"),status=root.querySelector("[role=status]");
 let generation=0;
 const clear=()=>{generation++;out.replaceChildren();status.textContent="";button.disabled=false;};
 input.oninput=clear;
 function add(tag,text,parent=out){const n=document.createElement(tag);n.textContent=text;parent.append(n);return n;}
 function table(titles){
  const wrap=add("div","");wrap.className="scroll";
  const t=add("table","",wrap),h=t.createTHead().insertRow(),body=t.createTBody();
  titles.forEach(title=>add("th",title,h));
  return cells=>{const row=body.insertRow();cells.forEach(v=>row.insertCell().textContent=v);};
 }
 const fmt=(v,f=100,u="%")=>Number.isFinite(v)?(v*f).toFixed(2)+u:"—";
 const pp=v=>fmt(v,100,""),bp=v=>fmt(v,10000,"");
 button.onclick=async()=>{
  clear();const id=generation,{current:run,pack}=context();
  if(!run){status.textContent="Recalculate the signal first.";return;}
  const block=input.valueAsNumber;
  const pause=async()=>{await new Promise(resolve=>setTimeout(resolve,0));if(id!==generation)throw Error("Cancelled");};
  button.disabled=true;status.textContent="Testing prior windows and resampling paired returns…";
  try{
   const base=pack.menus[run.menu],panel=pack.panels[base.period],menu=signalSubset(base,run.subset||"").menu,s=run.settings;
   const [tune,regimes,sim]=await Promise.allSettled([signalTune(panel,menu,run,pause),Promise.resolve().then(()=>signalRegimes(panel,run)),signalResample(run,block,pause)]);
   if(id!==generation)return;
   add("p",[signalScope(run),s.rule,s.start+" – "+s.end,s.lookback+" sessions","skip "+s.skip,s.count+" positions","buffer "+s.buffer,s.frequency,run.valuation,run.bp+" bp per side"].join(" · "));
   add("h4","Parameter selection");
   if(tune.status==="rejected")add("p",tune.reason.message);
   else{
    const r=tune.value;
    add("p",r.grid.length+" settings · Lookback ±21 sessions and position count ±1 within valid bounds. Highest net CAGR over 24 months selects the next 12 months. Ties favor smaller drawdowns, shorter lookbacks and fewer positions. Each test starts fresh.");
    if(!r.tests.length)add("p","Choose at least 36 full months.");
    else{
     add("p",r.wins+" wins, "+r.ties+" ties and "+(r.matched-r.wins-r.ties)+" losses against unchanged settings in "+r.matched+" matched years · median difference "+pp(r.median)+" pp. Unmatched years stay visible.");
     const row=table(["Training end","Test","Eligible","Lookback / count","Train CAGR","Training lead (pp)","Test CAGR","vs unchanged (pp)","SPY CAGR"]);
     for(const t of r.tests)row([t.cut,t.test+" – "+t.last,t.valid+" / "+r.grid.length,t.winner?t.winner.lookback+" / "+t.winner.count:"—",fmt(t.score),pp(t.margin),t.reason||fmt(t.cagr),t.fixed.reason||pp(t.edge),t.spyReason||fmt(t.spy)]);
    }
   }
   add("h4","Market regimes");
   add("p","Active signal by prior SPY trend over 126 sessions and prior 63-session volatility. High starts at 20% annualized. Daily means exclude the initial fill. Missing history stays unknown.");
   if(regimes.status==="rejected")add("p",regimes.reason.message);
   else{
    const row=table(["Prior state","Days","Episodes","Strategy (bp)","SPY (bp)","Difference (bp)","Days ahead"]);
    for(const r of regimes.value)row([r.state,r.n,r.episodes,bp(r.mean),bp(r.spy),bp(r.edge),fmt(r.winRate)]);
   }
   add("h4","Robustness simulations");
   if(sim.status==="rejected")add("p",sim.reason.message);
   else{
    const r=sim.value;
    add("p",r.beat+" of "+r.trials+" paths beat SPY, "+r.ties+" tied. "+r.losses+" paths ended below starting wealth. Paired "+r.block+"-session blocks wrap at the sample boundary. Seed "+r.seed+". Resamples realized net returns with one entry fee. This exercise does not forecast probabilities or rerun signals.");
    const row=table(["Metric","5th percentile","Median","95th percentile"]);
    row(["Net CAGR",...r.growth.map(x=>fmt(x))]);row(["Drawdown depth",...r.drawdown.map(x=>fmt(x))]);row(["vs SPY (pp)",...r.edge.map(pp)]);
   }
   const completed=Number(tune.status==="fulfilled"&&tune.value.matched>0)+
    Number(regimes.status==="fulfilled"&&regimes.value.some(r=>r.state!=="Unknown"))+Number(sim.status==="fulfilled");
   status.textContent=completed+" of 3 checks completed.";
  }catch(e){if(id===generation)status.textContent=e.message;}
  finally{if(id===generation)button.disabled=false;}
 };
 return clear;
};
