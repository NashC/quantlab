"use strict";
globalThis.signalExplorer=function(root,ctx,custom,apply){
 const el=(tag,parent,label)=>{
  const node=document.createElement(tag);node.textContent=label??"";parent.append(node);return node;
 };
 const pct=v=>Number.isFinite(v)?(v*100).toFixed(2)+"%":"—";
 const label=w=>Object.entries(w).map(([k,v])=>k+" "+pct(v)).join(" · ");
 const heading=el("h4",root,"Rebalancing and stress");
 const display=el("div",root);
 function render(weights,preview=false){
  display.replaceChildren();
  heading.textContent=(preview?"Preview · ":"Applied · ")+"Rebalancing and stress · "+label(weights);
  el("p",display,"Schedules start at the first fill. The drift rule checks monthly and resets all weights when any allocation moves at least the specified number of percentage points from target. All variants use strict returns.");
  const wrap=el("div",display);wrap.className="scroll";
  const t=el("table",wrap),head=t.createTHead().insertRow(),body=t.createTBody();
  for(const title of ["Schedule","Fills","CAGR","Volatility","Drawdown","Turnover","Fees per $10k","Peak","Trough","Recovery","Sessions from trough","Worst joint day","Portfolio return","SPY","AGG"])el("th",head,title);
  const schedules=[];
  for(const [mode,band] of [["monthly"],["quarterly"],["annual"],["drift",.02],["drift",.05],["drift",.10]]){
   const {net,reason,path,fills}=signalSchedule(ctx,weights,mode,band);
   const s=signalEpisodes(ctx,weights,path);
   const row=body.insertRow();
   for(const v of [band?"Drift "+Math.round(band*100)+" pp":mode,fills?.length??"—",reason||pct(net.cagr),pct(net?.volatility),pct(-net?.drawdown),pct(net?.turnover),
    net?"$"+(net.fees*10000).toFixed(2):"—",s?.peak??"—",s?.trough??"—",s?.recovered??(s?.trough?"Open":"—"),
    s?.elapsed??"—",s?.worst?.day??"—",pct(s?.worst?.change),pct(s?.worst?.equity),pct(s?.worst?.bond)])row.insertCell().textContent=v;
   schedules.push({mode,band,fills,net,reason,stress:s});
  }
  const s=schedules.find(x=>x.stress)?.stress;
  if(s)el("p",display,(s.joint==null?"Joint history unavailable.":s.joint+" sessions saw both SPY and AGG decline. The table shows the worst portfolio return on those dates.")+
   " Open recoveries show elapsed sessions. The hypothetical change at target weights is "+pct(s.shock)+" if SPY and EFA fall 30%, AGG falls 10%, and GLD and BIL stay flat.");
  return schedules;
 }
 const schedules=render(custom);
 const section=el("details",root);section.id="sigExplorer";
 el("summary",section,"Explore 126 allocations");
 el("p",section,"Each mix uses 20 percentage point increments. Green points earned the highest historical net growth available at their level of volatility or lower. The connecting line only guides the eye. Choose a point or use the list to inspect its schedules above.");
 const chart=el("div",section),result=el("p",section);
 const use=el("button",section,"Apply inspected weights");use.type="button";use.disabled=true;
 const restore=el("button",section,"Inspect custom weights");restore.type="button";restore.onclick=()=>{render(custom);section.open=false;};
 let rows,chosen;
 use.onclick=()=>{if(chosen)apply(chosen.weights);};
 section.ontoggle=()=>{
  if(!section.open){render(custom);return;}
  if(rows){if(chosen)render(chosen.weights,true);return;}
  rows=signalAllocations(ctx);
  const valid=rows.filter(x=>x.net);
  el("p",chart,valid.length+" eligible · "+valid.filter(r=>r.frontier).length+" on frontier · "+(rows.length-valid.length)+" blocked · "+ctx.frequency+" rebalancing");
  if(valid.length<rows.length)el("p",chart,"Exclusions include "+[...new Set(rows.filter(r=>r.reason).map(r=>r.reason))].join(", "));
  signalScatter(chart,rows,r=>{
   chosen=r;use.disabled=false;
   result.textContent=(r.frontier?"On frontier · ":"Off frontier · ")+label(r.weights)+" · CAGR "+pct(r.net.cagr)+" · volatility "+pct(r.net.volatility)+" · drawdown "+pct(-r.net.drawdown);
   render(r.weights,true);
  });
 };
 return ()=>({customSchedules:schedules,grid:rows});
};
