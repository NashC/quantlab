"use strict";
globalThis.mountSignalGuide=function(root,pack,labels){
 root.innerHTML='<details><summary>Guided strategy search</summary><p>Choose a universe and compare four rules. Training ends before the last two years. Only the training winner advances. Strict pricing, equal position weights, no skip or retention buffer.</p><div class="grid"><label>Search universe<select><option value="joined">Nine sectors · 2001–2020</option></select></label><label>Lookbacks (sessions)<input value="21,63,126" maxlength="60"></label><label>Position counts<input value="2,3" maxlength="60"></label><label>Schedule<select><option value="monthly">Monthly</option><option value="quarterly">Quarterly</option></select></label><label>Cost per side (bp)<input type="number" min="0" max="100" step="any" value="5"></label></div><button type="button">Search strategies</button><p role="status"></p><div class="output"></div><div class="plot" hidden></div></details>';
 const [universe,schedule]=root.querySelectorAll("select"),[looks,sizes,cost]=root.querySelectorAll("input"),button=root.querySelector("button");
 const status=root.querySelector("p[role]"),out=root.querySelector(".output"),chart=mountSignalChart(root.querySelector(".plot"));
 for(const [k,v] of Object.entries(labels))universe.add(new Option(v,k));
 const names={momentum:"Momentum",volatility:"Low volatility",reversal:"Reversal",downside:"Low downside deviation"};
 const label=s=>names[s.rule]+" · "+s.lookback+" sessions · "+s.count+" positions";
 const pct=x=>Number.isFinite(x)?(100*x).toFixed(2)+"%":"—";
 let generation=0;
 function clear(){generation++;out.replaceChildren();status.textContent="";button.disabled=false;chart(null);}
 for(const e of [universe,schedule,looks,sizes,cost])e.oninput=clear;
 function add(tag,value,parent=out){const el=document.createElement(tag);el.textContent=value;parent.append(el);return el;}
 function table(headers,parent=out){
  const box=add("div","",parent);box.className="scroll";
  const t=add("table","",box),h=t.createTHead().insertRow(),body=t.createTBody();
  headers.forEach(v=>add("th",v,h));
  return values=>{const tr=body.insertRow();values.forEach(v=>tr.insertCell().textContent=v);};
 }
 button.onclick=async()=>{
  clear();const id=generation;
  const pause=async()=>{await new Promise(resolve=>setTimeout(resolve,0));if(id!==generation||!root.contains(button))throw Error("Cancelled");};
  const start=performance.now();
  button.disabled=true;status.textContent="Testing each training configuration…";
  try{
   const m=pack.menus[universe.value];
   const {panel,menu}=m?{panel:pack.panels[m.period],menu:m}:signalSectorHistory(pack);
   const r=await signalSearch(panel,menu,{looks:looks.value,sizes:sizes.value,frequency:schedule.value,bp:cost.valueAsNumber},pause);
   if(id!==generation)return;
   add("h4",r.winner?label(r.winner):"Search blocked");
   add("p",panel.days.length+" cached sessions · train "+r.start+" – "+r.cut+" · evaluate "+r.test+" – "+r.end+". Each period starts fresh after warm-up. Repeated searches reuse the same evaluation dates.");
   if(r.winner)add("p","Training lead over "+label(r.runnerUp)+" · "+(100*r.lead).toFixed(3)+" pp. No substitution if the winner fails evaluation.");
   if(r.first)add("p","First evaluation target · "+r.first.fill+" using data through "+r.first.signal+" · "+r.first.selected.map(x=>x.code).join(", "));
   if(r.reason)add("p",r.reason);
   if(r.results){
    const row=table(["Evaluation","Net CAGR","Drawdown","Turnover","Fees per $10k","End per $10k"]);
    const lines=r.results.map((v,i)=>[["Selected","Equal universe","SPY"][i],v]);
    for(const [name,v] of lines)row([name,v.reason||pct(v.cagr),pct(-v.drawdown),pct(v.turnover),v.reason?'—':(v.fees*10000).toFixed(2),v.reason?"—":(v.nav*10000).toFixed(2)]);
    chart(r.days,lines);
   }
   const detail=add("details","");add("summary","All training attempts",detail);
   add("p","Highest net CAGR wins, then lower drawdown, shorter lookback and fewer positions. Exact ties follow display order. Reversal buys prior losers. Low downside deviation ranks by the annualized root mean square of negative returns, with gains counted as zero. Historical membership is retrospective.",detail);
   const training=table(["Rule","Net CAGR","Drawdown","Turnover"],detail);
   for(const v of r.rows)training([label(v.s),v.reason||pct(v.net?.cagr),pct(-v.net?.drawdown),pct(v.net?.turnover)]);
   status.textContent=r.valid+" of "+r.rows.length+" training runs available · "+Math.round(performance.now()-start)+" ms.";
  }catch(e){if(id===generation)status.textContent=e.message;}
  finally{if(id===generation)button.disabled=false;}
 };
 return clear;
};
