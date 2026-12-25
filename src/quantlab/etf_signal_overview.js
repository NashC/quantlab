"use strict";
globalThis.mountSignalOverview=function(root,context,labels){
 root.innerHTML='<details><summary>Portfolio research dashboard</summary><p>Blend momentum with low volatility. Each rule uses the active position count and retention buffer. Overlapping positions combine before trading costs. Momentum uses the active skip, zero when starting from low volatility.</p><label>Momentum share (%)<input type="number" min="0" max="100" step="any" value="50"></label><button type="button">Run portfolio dashboard</button><p role="status"></p><div class="output"></div><div class="chart" hidden></div></details>';
 const input=root.querySelector("input"),button=root.querySelector("button"),note=root.querySelector("p[role]"),out=root.querySelector(".output");
 const chart=mountSignalChart(root.querySelector(".chart"));
 let generation=0;
 function clear(){generation++;button.disabled=false;chart(null);out.replaceChildren();note.textContent="";}
 input.oninput=clear;
 const pct=v=>Number.isFinite(v)?(100*v).toFixed(2)+"%":"—";
 const edge=(a,b)=>Number.isFinite(a?.cagr-b?.cagr)?((a.cagr-b.cagr)*100).toFixed(2):"—";
 function add(tag,t,parent=out){const n=document.createElement(tag);n.textContent=t;parent.append(n);return n;}
 function table(cols,parent=out){
  const box=add("div","",parent);box.className="scroll";
  const t=add("table","",box),h=t.createTHead().insertRow(),body=t.createTBody();
  cols.forEach(v=>add("th",v,h));
  return values=>{const tr=body.insertRow();values.forEach(v=>tr.insertCell().textContent=v);};
 }
 button.onclick=async()=>{
  clear();const id=generation,{pack,current:run}=context(),share=input.valueAsNumber/100;
  if(!run||!Number.isFinite(share)||share<0||share>1){note.textContent="Recalculate the signal and enter 0–100%.";return;}
  const pause=async()=>{await new Promise(resolve=>setTimeout(resolve,0));if(id!==generation)throw Error("Cancelled");};
  button.disabled=true;note.textContent="Running matched portfolios and strict history checks…";
  try{
   const base=pack.menus[run.menu],panel=pack.panels[base.period],menu=signalSubset(base,run.subset||"").menu,s=run.settings;
   const plans=signalSleeves(panel,menu,s);
   const results=signalBlendNet(panel,plans,share,run,true);
   const [net,equal,spy]=results;
   const [tests,history]=await Promise.all([signalBlendValidation(panel,menu,run,share,pause),signalBlendHistory(pack,run,share,pause)]);
   if(id!==generation)return;
   const accounts=[["Fixed blend",net],["Momentum",signalBlendNet(panel,plans,1,run,true)[0]],["Low volatility",signalBlendNet(panel,plans,0,run,true)[0]],["SPY",spy||run.results[2]],["Equal universe",equal||run.results[1]]];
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
   chart(run.days,accounts.slice(0,4));
   note.textContent=tests.filter(t=>!t.reason).length+" of "+tests.length+" annual tests replayed · "+history.filter(h=>h.net).length+" of "+history.length+" strict windows replayed.";
  }catch(e){if(generation===id)note.textContent=e.message;}
  finally{if(generation===id)button.disabled=false;}
 };
 return clear;
};
