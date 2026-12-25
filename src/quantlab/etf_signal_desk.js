"use strict";
globalThis.mountSignalDesk=function(root){
 root.innerHTML='<h3>Matched accounts</h3><p></p><div class="scroll"><table><thead><tr><th>Plot</th><th>Account</th><th>Net CAGR</th><th>vs SPY (pp)</th><th>Drawdown</th><th>Annual turnover</th><th>Fees per $10k</th><th>End per $10k</th></tr></thead><tbody></tbody></table></div><div class="paths"></div>';
 const chart=mountSignalChart(root.querySelector(".paths")),body=root.querySelector("tbody");
 const pct=v=>(100*v).toFixed(2)+"%";
 return (run,extra=[])=>{
  body.replaceChildren();root.hidden=!run;
  if(!run){root.querySelector("p").textContent="";chart(null);return;}
  const [signal,equal,spy]=run.results;
  const rows=[["Signal",signal],["SPY",spy],["Equal universe",equal],...extra];
  const lines=[rows[0],rows[1],...extra.slice().reverse(),rows[2]].filter(([,r])=>!r.reason&&r.path).slice(0,4);
  const controls=[];
  function draw(){
   const shown=controls.filter(([box])=>box.checked).map(([,row])=>row);
   for(const [box] of controls)box.disabled=!box.checked&&shown.length>=4;
   root.querySelector("p").textContent=[signalScope(run),run.settings.start+" – "+run.settings.end,run.settings.frequency,run.bp+" bp",run.valuation,"Plot up to four accounts",shown.map(x=>x[0]).join(", ")].join(" · ");
   chart(run.days,shown);
  }
  for(const row of rows){
   const [name,r]=row,tr=body.insertRow(),cell=tr.insertCell();
   if(!r.reason&&r.path){
    const box=document.createElement("input");box.type="checkbox";box.checked=lines.includes(row);
    box.setAttribute("aria-label","Plot "+name);box.onchange=draw;cell.append(box);controls.push([box,row]);
   }
   tr.insertCell().textContent=name;
   if(r.reason){const td=tr.insertCell();td.colSpan=6;td.textContent=r.reason;continue;}
   for(const v of [pct(r.cagr),spy.reason?"—":((r.cagr-spy.cagr)*100).toFixed(2),pct(-r.drawdown),pct(r.turnover),(r.fees*10000).toFixed(2),(r.nav*10000).toFixed(2)])tr.insertCell().textContent=v;
  }
  draw();
 };
};
