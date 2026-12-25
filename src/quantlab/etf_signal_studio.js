"use strict";
globalThis.mountSignalStudio=function(root,panel,menu,run){
 root.innerHTML='<details><summary>Portfolio workspace · compare this signal</summary><p>Minimum variance uses 252 prior sessions and 20% correlation shrinkage. The cap applies to the optimized sleeve only. The remaining allocation follows 60/40 SPY/AGG. Risk shares include diversification effects and may be negative.</p><div class="grid"><label>Sleeve cap (%)<input type="number" min="25" max="100" value="40"></label><label>Optimized share (%)<input type="number" min="0" max="100" value="50"></label></div><button type="button">Compare matched accounts</button><div role="status"></div></details>';
 const out=root.querySelector("[role=status]"),fields=[...root.querySelectorAll("input")];
 fields.forEach(f=>f.oninput=()=>out.replaceChildren());
 root.querySelector("button").onclick=()=>{
  out.replaceChildren();
  const line=t=>{const p=document.createElement("p");p.textContent=t;out.append(p);};
  const pct=x=>(100*x).toFixed(2)+"%";
  const show=(name,r)=>line(name+" · "+(r.reason||("Net CAGR "+pct(r.cagr)+" · drawdown "+pct(-r.drawdown)+" · fees per $10k $"+(r.fees*10000).toFixed(2))));
  const {days,targets,valuation,bp,settings}=run,from=panel.days.indexOf(days[0]);
  const replay=orders=>replayTargets({days,columns:panel.columns,offset:from},orders,valuation,bp,[]);
  line([days[0],days.at(-1),settings.frequency,valuation,bp+" bp per side"].join(" · "));
  show("Current signal",run.results[0]);show("SPY",run.results[2]);
  for(const row of signalPassive(panel,menu,{from,to:from+days.length-1,targets}))
   show(row.name,row.reason?row:replay(row.orders));
  try{
   const {orders,last}=signalFunded(panel,menu,run,...fields.map(f=>f.valueAsNumber/100));
   const funded=replay(orders);
   show("Funded blend",funded);
   if(funded.reason)return;
   if(!last)return line("0% optimized · identical to the 60/40 control. No risk estimate required.");
   line("Last target "+last.fill+" using data through "+last.signal);
   last.codes.forEach((k,i)=>line(k+" · sleeve "+pct(last.sleeve[i])+" · funded "+pct(last.weights[i])+" · risk share "+pct(last.risk[i])));
  }catch(e){line("Blend unavailable · "+e.message);}
 };
};
