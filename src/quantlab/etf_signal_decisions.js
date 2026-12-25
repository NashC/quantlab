"use strict";
globalThis.mountSignalDecision=function(root,ctx,portfolios){
 const el=(tag,parent,label)=>{const n=document.createElement(tag);n.textContent=label??"";parent.append(n);return n;};
 const details=el("details",root);details.id="sigDecision";
 el("summary",details,"Compare optimized portfolios");
 el("p",details,"SPY, AGG, GLD and EFA · long only, fully invested. At each scheduled fill, use only prior closes. The default uses 252 sessions and shrinks correlations 20% toward zero. Maximum Sharpe uses historical means and a zero hurdle. No position cap.");
 const pct=v=>Number.isFinite(v)?(v*100).toFixed(2)+"%":"—";
 function table(headers){
  const box=el("div",details);box.className="scroll";
  const t=el("table",box),h=t.createTHead().insertRow(),body=t.createTBody();
  for(const v of headers)el("th",h,v);
  return values=>{const tr=body.insertRow();for(const v of values)tr.insertCell().textContent=v;};
 }
 let analysis;
 details.ontoggle=()=>{
  if(!details.open||analysis)return;
  analysis=signalOptWalk(ctx);
  const defaults=analysis.cases.filter(r=>r.sessions===252&&r.shrink===.2);
  const base=portfolios.find(r=>r.name==="60/40 SPY/AGG")?.net;
  const line=table(["Portfolio","Net CAGR","vs 60/40 (pp)","Drawdown","Volatility","Turnover","Fees per $10k","End per $10k"]);
  for(const r of [...defaults,...portfolios.filter(r=>r.name!=="Walk-forward")]){
   const n=r.net;
   line([r.method||r.name,r.reason||pct(n?.cagr),n&&base?((n.cagr-base.cagr)*100).toFixed(2):"—",pct(-n?.drawdown),pct(n?.volatility),pct(n?.turnover),n?(n.fees*10000).toFixed(2):"—",n?(n.nav*10000).toFixed(2):"—"]);
  }
  el("h4",details,"Allocation stability");
  el("p",details,"Shift is the share of capital that would move between a method’s default target and its alternative on the same date. Peak weight is the largest single ETF allocation at any fill. Each variant uses the full comparison period or shows its blocking reason.");
  const sensitivity=table(["Method","Sessions","Shrinkage","Mean shift","Max shift","Peak weight","Fills above 80%","Net CAGR","Drawdown"]);
  for(const r of analysis.cases)sensitivity([r.method,r.sessions,pct(r.shrink),pct(r.shift?.mean),pct(r.shift?.max),pct(r.peak),r.orders?r.concentrated+' / '+Object.keys(r.orders).length:'—',r.reason||pct(r.net?.cagr),pct(-r.net?.drawdown)]);
  const dates=Object.keys(defaults.find(r=>r.orders)?.orders||{});
  if(!dates.length)return;
  const picker=el("select",details);picker.setAttribute("aria-label","Inspect allocation date");
  for(const day of dates)picker.add(new Option(day,day));
  picker.value=dates.at(-1);
  const holder=el("div",details);
  picker.onchange=()=>{
   holder.replaceChildren();
   for(const r of defaults){
    const item=r.orders?.[picker.value];
    if(item)el("p",holder,r.method+" · through "+item[0]+" · "+analysis.codes.map(k=>k+" "+pct(item[1][k]||0)).join(" · "));
   }
  };
  picker.onchange();
 };
 return ()=>analysis;
};
