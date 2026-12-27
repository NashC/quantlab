"use strict";
const $=id=>document.getElementById(id), value=id=>$(id).value;
const text=(id,v)=>{$(id).textContent=v;};
const add=(node,tag,v)=>{const e=document.createElement(tag);e.textContent=v;node.append(e);return e;};
const money=x=>x.toLocaleString("en-US",{style:"currency",currency:"USD"});
const pct=x=>(x*100).toFixed(2)+"%";
const chosen=new Set();
let panel=null,canRun=false,series=null,busy=false;
const labels={strategy:"Strategy",reset:"Equal weight",hold:"Buy and hold",benchmark:"Benchmark"};
const colors={strategy:"#087166",reset:"#b24b1e",hold:"#645a9e",benchmark:"#41627a"};
const screens=["min_dollar_volume","max_volatility","cash_pct"];
const numbers=["lookback","delay","fee_bp","cap_pct"];
function note(message,bad=false){text("status",message);$("status").classList.toggle("bad",bad);}
async function request(body){
 const r=await fetch("/api/etf-lab",{method:"POST",headers:{"Content-Type":"application/json",
  "X-QuantLab-Token":document.querySelector('meta[name="quantlab-token"]').content},body:JSON.stringify(body)});
 const data=await r.json();
 if(!r.ok)throw Error(data.error||"Request failed");
 return data;
}
function lock(state){
 busy=state;$("combinations").disabled=$("impactOpen").disabled=state; $("forwardGrid").disabled=state;$("batch").disabled=$("attribute").disabled=state;
 $("period").disabled=state;$("setup").disabled=state||!panel;
 $("run").disabled=state||!canRun;
 $("matchedLoad").disabled=state;$("compareSaved").disabled=state;$("robust").disabled=state;
 for(const b of $("library").querySelectorAll("button,input"))b.disabled=state;
}
async function task(message,fn){
 if(busy)return;
 lock(true);note(message);
 try{await fn();}catch(e){note(e.message,true);$("status").scrollIntoView({block:"nearest"});}
 finally{lock(false);}
}
function stale(){
 clearFunding();
 coverageSymbols=null;updateCoverage(null);refreshHistory();
 $("history").hidden=true;
 $("results").hidden=true;$("empty").hidden=false;series=null;
 note(canRun?"Run to save these settings.":"Check history for this period before running.");
}
function matches(){
 const query=value("search").trim().toUpperCase();
 return panel.funds.filter(f=>[f.code,f.name,f.venue,f.exposure].join(" ").toUpperCase().includes(query));
}
function count(){
 text("count",chosen.size+" selected");
 text("chosen",[...chosen].sort().join(", "));
}
function funds(){
 const box=$("funds");box.replaceChildren();
 const rows=matches();
 text("all","Add matches ("+rows.length+")");
 for(const f of rows){
  const l=add(box,"label",""),c=add(l,"input","");
  c.type="checkbox";c.value=f.code;c.checked=chosen.has(f.code);
  const caption=add(l,"span",f.code+(f.warnings.length?" · Review warning":""));
  add(caption,"small",f.name+" · "+f.venue);
  c.onchange=()=>{if(c.checked)chosen.add(f.code);else chosen.delete(f.code);count();stale();};
 }
 count();
}
function coverage(data){
 const e=data.eligibility;
 $("exclusions").hidden=!e;
 $("reasons").replaceChildren();
 if(e)for(const [reason,n] of Object.entries(e.reasons).sort((a,b)=>b[1]-a[1]))add($("reasons"),"li",n.toLocaleString()+" · "+reason);
 text("eligibility",!e?"":e.excluded.toLocaleString()+" excluded. "+
   (e.former==null?"Former listing status unverified.":e.former.toLocaleString()+
    " marked delisted in the directory, including "+e.former_eligible+" eligible funds"+
    (e.former_symbols.length?" ("+e.former_symbols.join(", ")+")":"")+". "+e.caveat));
 text("coverage",(data.frozen?"Frozen · ":"")+data.funds.length.toLocaleString()+" eligible ETFs · "+
  data.publication.warnings+" with warnings · "+(data.publication.responses??"unknown").toLocaleString()+" receipts · "+data.publication.vintage);
}
function loadPanel(data,symbols,benchmark){
 $("history").hidden=true;
 panel=data;
 const codes=new Set(panel.funds.map(f=>f.code));
 chosen.clear();
 for(const s of symbols)if(codes.has(s))chosen.add(s);
 const select=$("benchmark");
 select.replaceChildren(new Option("No extra benchmark",""));
 for(const f of data.funds)select.add(new Option(f.code,f.code));
 select.value=codes.has(benchmark)?benchmark:"";
 $("search").value="";
 coverage(data);
 funds();
}
$("period").oninput=()=>{
 canRun=!!panel&&value("start")<value("end")&&panel.dates.includes(value("start"))&&panel.dates.includes(value("end"))&&panel.active;
 if(!canRun){text("eligibility","");$("exclusions").hidden=true;text("coverage","Use ordered trading dates within the window or recheck history.");}
 else coverage(panel);
 stale();lock(false);
};
function openSample(action){return task("Verifying cached ETF returns, volume and eligibility…",async()=>{
 canRun=false;
 if(panel)panel.active=false;
 clearFunding();
 $("results").hidden=true;$("history").hidden=true;$("empty").hidden=false;
 text("coverage","");text("eligibility","");$("exclusions").hidden=true;series=null;
 const reply=await request({action});
 $("start").value=reply.dates[0];$("end").value=reply.dates.at(-1);
 reply.active=true;canRun=true;
 loadPanel(reply,["SPY","QQQ","IWM","EFA","TLT","GLD"],"SPY");
 stale();note("Verified frozen sample. "+chosen.size+" starter funds selected. Select all eligible ETFs to test the full universe.");
});
}
$("frozen").onclick=()=>openSample("frozen");
$("one_year").onclick=()=>openSample("one_year");
$("ten_year").onclick=()=>openSample("ten_year");
$("expanded").onclick=()=>openSample("expanded");
$("inspect").onclick=()=>task("Checking the original receipts for these funds…",async()=>{
 $("history").hidden=true;
 if(!canRun||!panel)throw Error("Open the panel for this period first.");
 if(!chosen.size||chosen.size>12)throw Error("Choose between 1 and 12 ETFs to inspect.");
 const start=value("start"),end=value("end");
 const data=await request({action:"inspect",matrix:panel.matrix,symbols:[...chosen].sort(),start,end});
 $("history-rows").replaceChildren();
 const price=v=>v===null?"Missing":Number(v).toLocaleString("en-US",{maximumFractionDigits:6});
 for(const r of data.rows)row("history-rows",[r.code,price(r.first),price(r.last),r.missing_or_invalid,r.dividends,r.splits,r.isin||"Unknown"]);
 text("history-info",start+" – "+end+" · "+data.sessions+" sessions · "+data.responses.toLocaleString()+" receipts");
 $("history").hidden=false;
 note((data.reused?"Reused panel":"Loaded panel")+" in "+data.elapsed_ms+" ms.");
 $("history").scrollIntoView({block:"nearest"});
});
$("check").onclick=()=>task("Checking the local archive and warm-up history…",async()=>{
 const start=value("start"),end=value("end");
 if(!start||!end||start>=end)throw Error("Choose an ordered date range.");
 const prior=panel?[...chosen]:["SPY","QQQ","IWM","EFA","TLT","GLD"], benchmark=panel?value("benchmark"):"SPY";
 if(panel)panel.active=false;
 canRun=false;stale();note("Checking history. You can leave this page open.");
 let reply=await request({action:"qualify",start_year:+start.slice(0,4),end_year:+end.slice(0,4)});
 while(reply.state==="CHECKING"){
  await new Promise(resolve=>setTimeout(resolve,2200));
  reply=await request({action:"status",job:reply.job});
 }
 canRun=true;reply.active=true;loadPanel(reply,prior,benchmark);
 const removed=prior.filter(s=>!chosen.has(s));
 note("History checked. Review your selection."+(removed.length?" Unavailable in this period: "+removed.join(", "):""));
});
$("search").oninput=funds;
$("all").onclick=()=>{for(const f of matches())chosen.add(f.code);funds();stale();};
$("whole").onclick=()=>{
 $("search").value="";
 for(const f of panel.funds)chosen.add(f.code);
 funds();stale();
};
$("clear").onclick=()=>{chosen.clear();funds();stale();};
// Preserve all valid thresholds when opening a saved comparison.
for(let n=99;n>=50;n--){
 if(![...$("correlation").options].some(o=>o.value===String(n)))
  $("correlation").add(new Option((n/100).toFixed(2),String(n)),100-n);
}
function syncLimits(){
 const builder=$("build").checked;
 $("rules").hidden=$("rules").disabled=!builder;
 $("coreMethod").disabled=builder;
 if(builder){$("coreMethod").value="off";$("rule").value="off";$("compare").checked=false;}
 const mix=value("coreMethod")!=="off";
 const optimized=["min_variance","risk_parity"].includes(value("coreMethod"));
 $("optimizer").disabled=$("optimizer").hidden=!optimized;
 $("fixedInputs").hidden=$("coreWeights").disabled=optimized;
 $("mixFields").disabled=$("mixFields").hidden=!mix;
 $("rule").disabled=mix||builder;
 if(mix){$("rule").value="off";$("compare").checked=false;$("cap_pct").value=100;}
 const trial=value("rule")!=="off";
 $("trialSettings").hidden=!trial;
 $("periodN").disabled=!trial||value("rule")==="none";
 for(const k of ["ranking","allocation","delay","benchmark","cap_pct"])$(k).disabled=trial;
 if(trial)$("compare").checked=false;
 $("cap_pct").disabled=trial||mix;
 const disabled=value("ranking")==="none"||trial||mix||builder;
 $("compare").disabled=disabled;
 $("capsLabel").hidden=!builder;
 $("limits").disabled=$("limits").hidden=builder?!$("useCaps").checked:!trial&&(disabled||!$("compare").checked);
}
$("exampleLimits").onclick=()=>{
 $("asset_cap").value=40;$("flagged_cap").value=10;$("correlation").value=90;stale();
};
$("experiment").oninput=e=>{
 if(e.target.id==="rule"&&value("rule")!=="off"){
  $("ranking").value="momentum";$("allocation").value="equal";$("delay").value=1;
  $("benchmark").value="SPY";$("cap_pct").value=100;
 }
 syncLimits();
 if(e.target.id==="search")return;
 $("top_n").disabled=value("ranking")==="none";stale();
};
$("experiment").onsubmit=e=>{
 e.preventDefault();
 task("Simulating and saving the experiment…",async()=>{
  if(!canRun||chosen.size<2)throw Error("Choose at least two eligible funds.");
  if(!panel.dates.includes(value("start"))||!panel.dates.includes(value("end")))throw Error("Use trading sessions. Check for weekends or holidays.");
  const top=value("ranking")==="none"?0:+value("top_n");
  if(top>chosen.size)throw Error("Choose more funds or lower the top-funds count.");
  const settings={...panel.window,ranking:top?value("ranking"):"momentum",top_n:top,allocation:value("allocation"),
   frequency:value("frequency"),benchmark:value("benchmark"),sma:0,positive:false,max_volatility:0,
   max_drawdown:0,cash_pct:0,min_dollar_volume:0};
  for(const n of numbers)settings[n]=+value(n);
  const plan={matrix:panel.matrix,name:value("name").trim(),start:value("start"),end:value("end"),symbols:[...chosen].sort(),settings};
  const limits={asset_cap:+value("asset_cap"),flagged_cap:+value("flagged_cap"),correlation:+value("correlation")};
  if(value("rule")!=="off")plan.trial={rule:value("rule"),period:+value("periodN"),limits,execution:true};
  else if(top&&$("compare").checked)plan.risk=limits;
  if(["min_variance","risk_parity"].includes(value("coreMethod"))){
   const symbols=value("optSymbols").split(",").map(x=>x.trim().toUpperCase()).sort();
   plan.portfolio={method:value("coreMethod"),symbols,cap:+value("optCap"),tactical_pct:+value("mixPct")};
  }else if(value("coreMethod")!=="off"){
   const weights=Object.create(null);
   for(const item of value("coreWeights").split(",")){
    const [symbol,w,...extra]=item.trim().toUpperCase().split(/\s+/);
    if(!chosen.has(symbol)||symbol in weights||!/^\d+$/.test(w)||extra.length)
      throw Error("Use distinct selected tickers and percentages, for example SPY 50, TLT 30, GLD 20.");
    weights[symbol]=Number(w);
   }
   plan.portfolio={weights,method:value("coreMethod"),tactical_pct:+value("mixPct")};
  }
  if($("build").checked)for(const k of screens)settings[k]=+value(k);
  if($("build").checked)plan.builder={entry:value("entryRule"),period:+value("entryPeriod"),exit_drawdown:+value("exitDD"),volatility_target:+value("volTarget")};
  if(plan.builder&&$("useCaps").checked){
   if(!top&&limits.correlation)throw Error("Choose ranked funds for correlation limits.");
   plan.builder.limits=limits;
  }
  const response=await request({action:"run",plan});
  display(response);note("Saved locally. Repeating the same experiment reuses its receipt.");
  await library();
 });
};
let overlay=null,activeId=null,activeWidth=null;
function plot(el,days,lines,mode,slider,readout,redraw=draw){
 const w=el.clientWidth,h=el.clientHeight,d=devicePixelRatio;
 if(w<90)return;
 el.width=w*d;el.height=h*d;
 const ctx=el.getContext("2d");ctx.scale(d,d);ctx.font="11px system-ui";
 const falling=mode==="drawdown",fmt=falling?pct:money;
 el.setAttribute("aria-label",falling?"Drawdown from peak":"Daily net wealth in dollars");
 const curves=lines.map(line=>{
  let peak=10000;
  return falling?line.path.map(v=>{peak=Math.max(peak,v);return v/peak-1;}):line.path;
 });
 const vals=curves.flat(),low=falling?Math.min(-.01,...vals):Math.min(10000,...vals)-1;
 const high=falling?0:Math.max(10000,...vals)+1;
 const y=v=>14+(high-v)/(high-low)*(h-46),x=i=>70+i*(w-77)/(days.length-1);
 const pos=Number(slider.value);
 for(let i=0;i<=4;i++){
  const v=low+i*(high-low)/4;
  ctx.fillStyle="#445962";ctx.fillText(falling?pct(v):"$"+Math.round(v).toLocaleString("en-US"),0,y(v)+4);
  ctx.strokeStyle="#d7e3e1";ctx.beginPath();ctx.moveTo(70,y(v));ctx.lineTo(w,y(v));ctx.stroke();
 }
 ctx.fillText(days[0],70,h-6);ctx.fillText(days.at(-1),w-66,h-6);
 ctx.strokeStyle="#789";ctx.beginPath();ctx.moveTo(x(pos),10);ctx.lineTo(x(pos),h-25);ctx.stroke();
 readout.replaceChildren();add(readout,"strong",days[pos]);
 lines.forEach((line,j)=>{
  const path=curves[j];
  ctx.strokeStyle=ctx.fillStyle=line.color;ctx.lineWidth=j?1.6:2.5;
  ctx.setLineDash([[],[6,3],[2,3],[9,3,2,3]][j]);
  ctx.beginPath();path.forEach((v,i)=>ctx.lineTo(x(i),y(v)));ctx.stroke();
  ctx.beginPath();ctx.arc(x(pos),y(path[pos]),3,0,2*Math.PI);ctx.fill();
  add(readout,"div",line.name+" · "+fmt(path[pos])).style.color=line.color;
 });
 el.onpointermove=e=>{
  const next=Math.max(0,Math.min(days.length-1,Math.round((e.offsetX-70)*(days.length-1)/(w-77))));
  if(next!==pos){slider.value=next;redraw();}
 };
}
function draw(){
 if(series&&!$("results").hidden)plot($("chart"),series.days,Object.entries(series.wealth).map(([k,path])=>({
  path,color:colors[k],name:k==="benchmark"?value("benchmark"):labels[k]})),value("chartMode"),$("cursor"),$("values"));
 if(overlay&&!$("savedView").hidden)plot($("savedChart"),overlay[0].days,overlay.map((r,i)=>({
  path:r.wealth,name:r.name+" · "+r.id.slice(0,6),color:Object.values(colors)[i]})),value("savedMode"),$("savedCursor"),$("savedValues"));
}
window.onresize=draw;
for(const k of ["cursor","chartMode","savedCursor","savedMode"])$(k).oninput=draw;
function allocations(){
 const fill=series?.rebalances[+value("fillDate")];
 $("bars").replaceChildren();if(!fill)return;
 const holdings=fill.positions.filter(p=>p.weight>0).sort((a,b)=>b.weight-a.weight);
 holdings.push({symbol:"Cash",weight:fill.cash});
 for(const p of holdings){
  const bar=add($("bars"),"div","");
  add(bar,"strong",p.symbol);
  add(bar,"i","").style.width=pct(p.weight);add(bar,"span",pct(p.weight));
 }
}
$("fillDate").onchange=allocations;
$("allocations").ontoggle=()=>{if($("allocations").open)allocations();};
$("forwardGrid").onclick=()=>task("Selecting on prior years and testing each following year…",async()=>{
 const d=await request({action:"forward_grid",id:activeId});
 for(const k of ["forwardRows","continuousRows","lagRows","switchRows"])$(k).replaceChildren();
 const meta=d.summary[0];
 text("forwardTime",meta.start+" – "+meta.end+" · "+meta.fee_bp+" bp per side · loaded in "+d.load_seconds.toFixed(2)+" s · replay and tests in "+d.compute_seconds.toFixed(2)+" s");
 text("switchNote",d.switches+" rule changes · "+money(d.switch_fill_fees)+" total fees on those fills, including regular rebalancing.");
 for(const a of d.summary){
  const model=a.model==="benchmark"?value("benchmark"):labels[a.model], own=a.model==="strategy";
  row("continuousRows",[model,pct(a.cagr),pct(-a.drawdown),pct(a.volatility),pct(a.turnover),money(a.cost),
      own?"—":money(a.net_gap),own?"—":money(a.fee_gap),own?"—":pct(a.tracking_error),a.information_ratio==null?"—":a.information_ratio.toFixed(2)]);
  if(!own&&a.windows)row("lagRows",[model,a.worst_start+" – "+a.worst_end,pct(a.worst_gap),a.lagging+" / "+a.windows]);
 }
 for(const f of d.switches_log)row("switchRows",[f.decision,f.fill,pct(f.turnover),money(f.fee)]);
 for(const f of d.folds){
  const a=f.strategy,w=f.winner;
  row("forwardRows",[f.train_start.slice(0,4)+"–"+f.train_end.slice(0,4),w.lookback+" · "+w.frequency,pct(w.wealth/10000-1),f.year,pct(a.ending_wealth/10000-1),pct(f.baseline.ending_wealth/10000-1),pct(-a.max_drawdown),money(a.cost)]);
 }
 $("forwardView").hidden=false;note(d.folds.length+" separate test years completed.");
});
$("batch").onclick=()=>task("Running six variations and saving successful experiments…",async()=>{
 const d=await request({action:"batch",id:activeId});
 $("batchRows").replaceChildren();
 for(const r of d.rows){
  const a=r.account;
  row("batchRows",[r.lookback,r.frequency,a?pct(a.cagr):"—",a?pct(-a.max_drawdown):"—",a?money(a.cost):"—",a?money(a.ending_wealth-r.baseline.ending_wealth):"—",r.error||r.id.slice(0,10)]);
 }
 const g=d.summary;
 text("gridSummary",g.complete?g.wins+" of six finished ahead of rebalanced equal weight on their own schedule. Median CAGR "+pct(g.median_cagr)+" (range "+pct(g.min_cagr)+" to "+pct(g.max_cagr)+"). Worst drawdown "+pct(-g.worst_drawdown)+". The six runs share dates and funds.":g.count+" of six completed. Summary withheld until all variations succeed.");
 $("batchView").hidden=false;
 await library();
 note(d.rows.filter(r=>r.id).length+" of six variations saved or reused. These tests share the same history.");
});
$("attribute").onclick=()=>task("Reconciling daily positions and trading costs…",async()=>{
 const d=await request({action:"attribution",id:activeId});
 text("netNote",money(d.gross)+" gross · "+money(d.fees)+" costs · "+money(d.net)+" net. Amounts are rounded independently. Components and asset classes each explain the same total. "+d.fee_policy);
 $("groupRows").replaceChildren();$("fundRows").replaceChildren();
 for(const [label,group] of [["Component",d.components],["Asset",d.assets]])
  for(const [key,n] of Object.entries(group))row("groupRows",[label+" · "+key,money(n)]);
 for(const f of d.funds)row("fundRows",[f.symbol,f.asset,money(f.gross),money(f.fees),money(f.net)]);
 $("relativeView").hidden=!d.relative;
 $("relativeRows").replaceChildren();
 if(d.relative){
  const r=d.relative;
  text("relativeNote","Strategy minus "+r.benchmark+" · "+money(r.net_gap)+" net difference · "+money(r.gross_gap)+" gross difference · "+money(r.fee_gap)+" cost difference. Each row subtracts the benchmark position in that ETF.");
  for(const f of r.funds)row("relativeRows",[f.symbol,money(f.net)]);
 }
 $("attributionView").hidden=false;note("Contributions reconciled to saved wealth and fees.");
});
$("robust").onclick=()=>task("Replaying the saved plan at three lookbacks…",async()=>{
 const report=await request({action:"sensitivity",id:activeId});
 for(const id of ["widthRows","regimeRows","yearRows"])$(id).replaceChildren();
 for(const [n,a] of Object.entries(report.lookbacks)){
  row("widthRows",[n,pct(a.cagr),pct(-a.max_drawdown),money(a.cost)]);
  if(+n===activeWidth)$("widthRows").lastChild.className="current";
 }
 const fmt=x=>x==null?"—":pct(x);
 for(const x of report.regimes)row("regimeRows",[x.label,x.sessions,fmt(x.strategy),fmt(x.benchmark)]);
 for(const x of report.years)row("yearRows",[x.year+(x.partial?" (partial)":""),pct(x.strategy),pct(x.benchmark)]);
 const r=report.rolling;
 text("rollingNote",r.window_count?"Worst 252 sessions "+fmt(r.worst_252)+" · Beat benchmark in "+fmt(r.beat_rate)+" of "+r.window_count+" overlapping windows.":"Insufficient sessions for 252-day windows.");
 $("robustView").hidden=false;note("Sensitivity complete. Saved inputs unchanged.");
});
function row(id,values){
 const tr=add($(id),"tr","");
 values.forEach((v,i)=>add(tr,i?"td":"th",v));
}
function analysis(plan,comparison){
 $("rule").value=plan.trial?.rule??"off";
 $("periodN").value=plan.trial?.period??200;
 $("useCaps").checked=!!plan.builder?.limits;
 $("compare").checked=!!plan.risk;
 for(const k of ["asset_cap","flagged_cap","correlation"])$(k).value=(plan.risk??plan.trial?.limits??plan.builder?.limits)?.[k]??(k==="correlation"?0:100);
 syncLimits();
 $("analysis").hidden=!comparison;
 for(const k of ["rankings","concentration","losses","months","evidence"])$(k).replaceChildren();
 if(!comparison)return;
 const names={momentum:"Momentum",low_volatility:"Low volatility",risk_adjusted:"Mean / volatility"};
 for(const r of comparison.rankings){
  row("rankings",[names[r.ranking],pct(r.original.cagr),pct(-r.original.max_drawdown),
      pct(r.limited.cagr),pct(-r.limited.max_drawdown),pct(r.mean_cash)]);
 }
 const selected=comparison.rankings.find(r=>r.ranking===plan.settings.ranking);
 text("cashNote",names[selected.ranking]+" held "+pct(selected.mean_cash)+" cash on average at fills. "+
  "Cash earns zero. Lower exposure can reduce both returns and drawdowns.");
 const corr=x=>x==null?"—":x.toFixed(3);
 const signals=comparison.concentration;
 const high=signals.filter(x=>x.max_correlation>.95).length;
 const tags=Object.values(comparison.classification), flagged=tags.filter(x=>x.flagged);
 text("riskNote",names[plan.settings.ranking]+" · "+high+" of "+signals.length+
  " signals had a held pair above 0.95 correlation. "+flagged.length+" selected funds flagged, including "+
  flagged.filter(x=>!x.reviewed).length+" based on name signals. "+tags.filter(x=>x.asset==="Unknown").length+
  " have unknown asset class. Labels are retrospective.");
 for(const x of signals)row("concentration",[x.decision,x.largest_asset,pct(x.asset_weight),
   pct(x.flagged_weight),pct(x.unreviewed_weight),x.effective_count.toFixed(1),corr(x.mean_correlation),corr(x.max_correlation)]);
 const loss=comparison.loss;
 text("episode",!loss?"Complete holdings are unavailable for this large run.":!loss.trough?"No drawdown.":
  loss.peak+" to "+loss.trough+" · "+money(loss.net)+" net including "+money(loss.fees)+
  " fees · "+(loss.recovered?"Recovered "+loss.recovered:"Unrecovered at end"));
 if(loss)for(const [month,total] of Object.entries(loss.months).sort()){
  const worst=Object.entries(loss.monthly_funds[month]).filter(([,v])=>v<0).sort((a,b)=>a[1]-b[1])[0];
  row("months",[month,money(total),worst?.[0]??"—",worst?money(worst[1]):"—"]);
 }
 if(loss)for(const x of loss.funds)row("losses",[x.symbol,money(x.gross),money(x.fees),money(x.net),x.points.toFixed(2)+" pp"]);
 for(const symbol of plan.symbols){
  const x=comparison.classification[symbol];
  row("evidence",[symbol,x.asset,x.exposure,x.basis]);
 }
}
function showTrial(data){
 $("trialView").hidden=!data;
 for(const k of ["trialRows","walkRows","datedRows"])$(k).replaceChildren();
 if(!data)return;
 const names={original:"Original",screened:"Screened",limited:"With limits",replacement:"Replacement",diversified:"Diversified"};
 text("trialNote","Original momentum had a CAGR of "+pct(data.original.cagr)+" and a "+pct(data.original.max_drawdown)+" drawdown. The chart shows screened momentum before limits.");
 for(const [key,v] of Object.entries(data.rows))row("trialRows",[names[key],pct(v.account.cagr),pct(-v.account.max_drawdown),
  pct(v.mean_cash),v.mean_held.toFixed(1),pct(v.matched.cagr),pct(-v.matched.max_drawdown),pct(v.market.cagr),pct(-v.market.max_drawdown)]);
 const execution=data.execution;
 $("executionView").hidden=!execution;
 $("executionRows").replaceChildren();$("annualRows").replaceChildren();
 if(execution){
  const a=execution.accounts, fmt=v=>v==null?"—":pct(v);
  text("executionNote",execution.start+" – "+execution.end+" · "+execution.fills+
   " scheduled fills · "+execution.switches+" strategy changes. Each account starts with $10,000 and pays trading costs."+
   (a.bil?"":" Include BIL in the selection for a reserve comparison."));
  for(const [k,title] of [["cash","Idle cash"],["bil","BIL reserve"],["spy","SPY"]]){
   const v=a[k];if(!v)continue;
   const r=v.rolling;
   row("executionRows",[title,money(v.ending_wealth),pct(v.cagr),pct(-v.max_drawdown),money(v.cost),
     fmt(r.worst_252),k==="spy"?"—":fmt(r.beat_rate),r.underwater_sessions+" sessions",fmt(r.downside_capture)]);
  }
  if(a.bil)text("executionNote",$("executionNote").textContent+" BIL changed ending wealth by "+
    money(a.bil.ending_wealth-a.cash.ending_wealth)+" after trading costs.");
  for(const c of execution.changes){
   const y=c.fill.slice(0,4);
   row("annualRows",[c.signal,c.fill,names[c.winner],pct(a.cash.annual[y]),fmt(a.bil?.annual[y]),pct(a.spy.annual[y])]);
  }
 }
 const better=data.walk.folds.filter(f=>f.test_return>f.benchmark_return).length;
 text("walkNote",data.walk.folds.length?better+" of "+data.walk.folds.length+
  " test years beat SPY. "+data.walk.limitations.join(" "):"Choose at least three complete calendar years.");
 for(const f of data.walk.folds)row("walkRows",[f.year,names[f.winner],pct(f.training_return),pct(f.test_return),pct(f.benchmark_return)]);
 const unique=new Set();
 let held=0, documented=0;
 for(const d of data.evidence){
  held+=d.held;
  for(const [symbol,v] of Object.entries(d.documented)){
   documented++;unique.add(symbol);
   const age=Math.floor((Date.parse(d.signal)-Date.parse(v.available))/86400000);
   row("datedRows",[d.signal,symbol,v.exposure,v.effective,v.available+" · "+age+" days earlier"]);
   const cell=$("datedRows").lastElementChild.insertCell();
   if(v.source?.startsWith("https://")){
    const a=add(cell,"a","Source");a.href=v.source;a.target="_blank";a.rel="noopener noreferrer";
   }
  }
 }
 text("datedNote",documented+" of "+held+" holdings across signals have dated evidence covering "+unique.size+" distinct funds. Each disclosure is the last recorded observation. Continuity and all other holdings remain unverified. Evidence does not change selection.");
}
function display({plan,result,id,catalog,can_run}){
 const s=plan.settings;
 canRun=can_run;catalog.active=canRun;
 for(const k of ["start","end","name"])$(k).value=plan[k];
 for(const k of [...numbers,"frequency","allocation"])$(k).value=s[k];
 $("ranking").value=s.top_n?s.ranking:"none";$("top_n").disabled=!s.top_n;$("top_n").value=s.top_n||1;
 loadPanel(catalog,plan.symbols,s.benchmark);
 $("coreMethod").value=plan.portfolio?.method??"off";
 $("mixView").hidden=!result.portfolio;
 if(result.portfolio){
  const mix=plan.portfolio,stats=result.portfolio;
  if(mix.symbols){$("optSymbols").value=mix.symbols.join(", ");$("optCap").value=mix.cap;}
  else $("coreWeights").value=Object.entries(mix.weights).map(([s,w])=>s+" "+w).join(", ");
  $("mixPct").value=mix.tactical_pct;
  const overlap=stats.signals.reduce((sum,s)=>sum+s.overlap,0)/stats.signals.length;
  const meanCash=1-stats.signals.reduce((sum,x)=>sum+x.invested,0)/stats.signals.length;
  const difference=result.accounts.strategy.ending_wealth-stats.core.ending_wealth;
  text("mixNote",(100-mix.tactical_pct)+"% core · "+mix.tactical_pct+"% ranked · "+pct(overlap)+" mean overlap before blending · "+pct(Math.max(0,meanCash))+" average cash at fills. The blend ended "+money(difference)+" relative to the core alone. Components show separate $10,000 accounts.");
  $("mixRows").replaceChildren();
  for(const [label,a] of [["Core",stats.core],["Ranked",stats.tactical],["Combined",result.accounts.strategy]])
   row("mixRows",[label,money(a.ending_wealth),pct(a.cagr),pct(-a.max_drawdown),money(a.cost)]);
 }
 for(const k of screens)$(k).value=s[k]??0;
 $("build").checked=!!plan.builder;
 $("builderNote").hidden=!plan.builder;
 if(plan.builder){
  const b=plan.builder,a=result.builder;
  $("entryRule").value=b.entry;$("entryPeriod").value=b.period;$("exitDD").value=b.exit_drawdown;$("volTarget").value=b.volatility_target;
  const counts=result.rebalances[0]?.counts;
  const funnel=counts?"First rebalance · "+counts.liquid+" liquid · "+counts.passing+" passed · "+counts.selected+" selected · "+counts.invested+" invested. ":"";
  text("builderNote",funnel+(b.limits?a.constrained+" fills constrained. ":"")+"All rebalances · "+a.filtered+" picks withheld · "+a.scaled+" volatility reductions · "+(a.mean_cash===null?"No fills":pct(a.mean_cash)+" mean target cash"));
 }
 clearFunding();
 choices.clear();
 $("impactCandidate").replaceChildren(new Option("Saved strategy",""));
 $("impactRows").replaceChildren();
 $("impactView").hidden=$("comboView").hidden=true;
 $("impactOpen").hidden=plan.end>"2020-12-31"||result.detail_stride!==1;
 coverageSymbols=$("impactOpen").hidden?null:plan.symbols;
 refreshHistory();
 updateCoverage(coverageSymbols);
 $("combinations").hidden=plan.end>"2020-12-31"||!s.top_n||!!(plan.portfolio||plan.trial||plan.risk);
 $("forwardGrid").hidden=plan.end>"2020-12-31"||!!(plan.portfolio||plan.trial||plan.risk)||+plan.end.slice(0,4)-+plan.start.slice(0,4)<2;
 $("forwardView").hidden=$("batchView").hidden=$("attributionView").hidden=true;
 $("batch").hidden=!can_run;$("attribute").hidden=result.detail_stride!==1;
 analysis(plan,result.comparison);showTrial(result.trial);
 text("title",plan.name);text("subtitle",(catalog.frozen?"Frozen · ":"")+plan.start+" – "+plan.end+" · "+plan.symbols.length+" funds · "+result.fills+" fills · "+s.fee_bp+" bp per side");
 const delta=result.accounts.strategy.ending_wealth-result.accounts.reset.ending_wealth;
 text("gap",money(delta)+" vs rebalanced equal weight");
 for(const k of ["legend","metrics","trades"])$(k).replaceChildren();
 for(const k of Object.keys(labels)){
  const a=result.accounts[k];if(!a)continue;
  const title=k==="benchmark"?s.benchmark:labels[k];
  add($("legend"),"span",title).style.color=colors[k];
  row("metrics",[title,money(a.ending_wealth),pct(a.ending_wealth/10000-1),pct(a.cagr),pct(-a.max_drawdown),money(a.cost),a.turnover.toFixed(2)+"×"]);
 }
 const flagged=catalog.funds.filter(f=>f.warnings.length&&(chosen.has(f.code)||f.code===s.benchmark));
 text("warnings",flagged.length+" selected funds or benchmarks carry warnings. Inspect the data explorer before interpreting results.");
 text("stride","Every "+result.detail_stride+" fill(s) shown, including the last.");
 for(const r of result.rebalances)row("trades",[r.decision,r.fill,r.positions.filter(x=>x.weight>0).map(x=>x.symbol+" "+pct(x.weight)).join(", ")||"Cash",pct(r.cash),money(r.fee)]);
 text("receipt",id+(catalog.frozen?" · Frozen matrix ":" · Matrix ")+plan.matrix);
 $("results").hidden=false;$("empty").hidden=true;series=result;refreshHistory();
 activeId=id;activeWidth=s.lookback;$("robustView").hidden=true;$("robust").hidden=!s.benchmark;
 $("fillDate").replaceChildren(...result.rebalances.map((r,i)=>new Option(r.fill,i)));
 $("fillDate").selectedIndex=result.rebalances.length-1;
 if($("allocations").open)allocations();
 $("cursor").max=result.days.length-1;
 $("cursor").value=$("cursor").max;draw();
 $("results").scrollIntoView({block:"nearest"});
}
let matchedRows=null,matchedInputs=null,matchedCache=null;
mountRankLimits($("matchedLimits"));
function clearEvidence(){
 $("allocationEvidence").hidden=true;
 for(const id of ["evidenceName","frontierNote","riskSplit","passiveRows","missSummary","missRows"])$(id).replaceChildren();
}
function inspectAllocation(item){
 clearEvidence();
 const pp=x=>x.toFixed(2)+" pp";
 const risk=riskSplit(item),passive=passiveComparison(item),periods=[];
 const growth=$("rankGrowth").valueAsNumber,loss=$("rankDrawdown").valueAsNumber;
 rollingConsistency(item.paths,growth,loss,periods);
 text("evidenceName",item.name+" · "+item.weight+"% initial allocation");
 text("frontierNote",item.dominatedBy?"Better growth or drawdown without sacrificing the other measure · "+item.dominatedBy:"On the growth and drawdown frontier.");
 text("riskSplit",risk?"Annualized volatility "+pct(risk.total)+" · Holdings contribution "+pp(100*risk.holdings)+" · Strategy contribution "+pp(100*risk.strategy)+
   " · Daily return correlation "+(risk.correlation==null?"unavailable":risk.correlation.toFixed(3))+" · ETF overlap at entry "+pct(risk.overlap)+" (shared ticker weights, cash excluded). A negative contribution offsets portfolio risk.":"Insufficient return history for risk attribution.");
 for(const r of passive)row("passiveRows",[r.label,pct(r.growth),pct(-r.loss),pp(100*r.cagr),pp(100*r.drawdown)]);
 if(!passive.length)row("passiveRows",["Unavailable","—","—","—","—"]);
 const active=Number.isFinite(growth)||Number.isFinite(loss);
 const breakdown=periods.reduce((a,r)=>{
  if(r.growthMiss&&r.lossMiss)a[2]++;
  else if(r.growthMiss)a[0]++;
  else if(r.lossMiss)a[1]++;
  return a;
 },[0,0,0]);
 const missed=periods.filter(r=>r.growthMiss||r.lossMiss);
 text("missSummary",!periods.length?"Fewer than 252 return intervals.":active?missed.length+" of "+periods.length+" windows missed a limit · "+breakdown[0]+" growth only · "+breakdown[1]+" drawdown only · "+breakdown[2]+" both. Worst growth changes first.":"No growth or drawdown limits set. Worst growth changes first.");
 for(const r of periods.sort((a,b)=>a.change-b.change)){
  row("missRows",[r.start+" – "+r.end,pp(r.change),pp(r.improvement),[r.growthMiss?"Growth":"",r.lossMiss?"Drawdown":""].filter(Boolean).join(" + ")||"—"]);
 }
 $("allocationEvidence").hidden=false;
 $("allocationEvidence").scrollIntoView({block:"nearest"});
}
function resetMatched(clear=false){
 clearEvidence();
 if(clear)matchedRows=null;
 matchedInputs=null;matchedCache=null;
 $("matchedPanel").hidden=!matchedRows;
 $("matchedControls").hidden=true;
 $("matchedRows").replaceChildren();
 text("matchedSummary","");text("matchedStatus","");
}
function renderMatched(){
 clearEvidence();
 $("matchedRows").replaceChildren();text("matchedSummary","");
 if(!snapshot||!matchedInputs)return;
 try{
  const weights=value("matchedWeights").split(",").map(x=>/^\d+$/.test(x.trim())?Number(x):NaN);
  const key=value("matchedWeights");
  if(matchedCache?.key!==key){
   const started=performance.now();
   const items=sweepAllocations(matchedInputs,snapshot,weights);
   matchedCache={key,items,elapsed:performance.now()-started};
  }
  const ranked=allocationFrontier(rankAllocations(matchedCache.items));
  const pp=x=>(x*100).toFixed(2)+" pp";
  const b=ranked[0].baseline;
  text("matchedSummary","Snapshot "+snapshot.as_of+" · Original CAGR "+pct(b.cagr)+" · Drawdown "+pct(-b.drawdown)+" · "+ranked.length+" hypothetical allocations · "+matchedCache.elapsed.toFixed(1)+" ms for allocation calculations"+(snapshot.as_of>matchedRows[0].start?" · Snapshot postdates the start. Hindsight risk.":""));
  for(const item of ranked){
   const f=item.funded;
   const roll=rollingConsistency(item.paths,$("rankGrowth").valueAsNumber,$("rankDrawdown").valueAsNumber);
   row("matchedRows",[item.name,item.weight+"%",item.incomplete?"Incomplete":item.checked?item.met+"/"+item.checked:"—",
    pp(f.cagr-b.cagr),pp(b.drawdown-f.drawdown),f.volatility==null?"—":pct(f.volatility),pct(f.turnover),money(f.cost),pct(f.largest),
    roll?.passed!=null?roll.passed+"/"+roll.count:"—",roll?roll.worst.toFixed(2)+" pp":"—",item.dominatedBy?"Better option exists":"On frontier"]);
   const button=add($("matchedRows").lastElementChild.insertCell(),"button","Inspect");
   button.type="button";
   button.setAttribute("aria-label","Inspect "+item.name+" at "+item.weight+"%");
   button.onclick=()=>{try{inspectAllocation(item);}catch(e){clearEvidence();text("matchedSummary",e.message);}};
  }
 }catch(e){$("matchedRows").replaceChildren();text("matchedSummary",e.message);}
}
$("matchedControls").oninput=renderMatched;
$("matchedLoad").onclick=()=>task("Verifying matched histories…",async()=>{
 const current=snapshot,rows=matchedRows;
 if(!current||!rows)throw Error("Open a holdings snapshot and compare matched experiments first.");
 resetMatched();
 const inputs=await loadMatched(rows,request);
 if(current!==snapshot||rows!==matchedRows)throw Error("Inputs changed. Compare again.");
 matchedInputs=inputs;$("matchedControls").hidden=false;
 text("matchedStatus","Verified "+inputs.length+" experiments · "+rows[0].start+" – "+rows[0].end);
 renderMatched();note("Verified histories. Weight and limit changes run in this tab.");
});
$("compareSaved").onclick=()=>task("Verifying each saved experiment…",async()=>{
 resetMatched(true);$("savedView").hidden=true;
 const ids=[...$("library").querySelectorAll("input:checked")].map(x=>x.value);
 if(ids.length<2||ids.length>4)throw Error("Select two to four saved experiments.");
 const data=await request({action:"compare_saved",ids});
 if(data.matched&&data.rows.every(r=>r.end<="2020-12-31")){
  matchedRows=data.rows;$("matchedPanel").hidden=false;
 }
 $("savedRows").replaceChildren();
 for(const item of data.rows){
  const a=item.account;
  row("savedRows",[item.name+" · "+item.id.slice(0,10),item.start+" – "+item.end,item.count,item.frequency+" / "+(item.benchmark||"none"),item.fee+" bp / "+item.delay+"d",money(a.ending_wealth),pct(a.cagr),pct(-a.max_drawdown),money(a.cost)]);
 }
 text("savedNote",data.matched?"Same dates, matrix, funds, fee, delay, frequency and benchmark.":"Different inputs · "+data.differences.join(", ")+". Interpret results separately.");
 $("allocRows").replaceChildren();$("allocHead").replaceChildren();
 const columns=data.rows.map(r=>r.allocation);
 row("allocHead",["ETF",...data.rows.map(r=>r.id.slice(0,10)+" · "+r.fill)]);
 const syms=[...new Set(columns.flatMap(c=>Object.keys(c)))];
 const biggest=s=>Math.max(...columns.map(c=>c[s]??0));
 syms.sort((a,b)=>biggest(b)-biggest(a)||a.localeCompare(b));
 for(const s of syms)row("allocRows",[s,...columns.map(c=>pct(c[s]??0))]);
 row("allocRows",["Idle cash",...data.rows.map(r=>pct(r.cash))]);
 overlay=data.rows.every(r=>r.start===data.rows[0].start&&r.end===data.rows[0].end&&r.days.length===data.rows[0].days.length&&r.days.every((day,i)=>day===data.rows[0].days[i]))?data.rows:null;
 $("overlay").hidden=!overlay;
 if(!overlay)$("savedNote").textContent+=" Chart hidden because trading dates differ.";
 if(overlay){$("savedCursor").max=overlay[0].days.length-1;$("savedCursor").value=$("savedCursor").max;}
 $("savedView").hidden=false;draw();$("savedView").scrollIntoView({block:"nearest"});
 note("Verified "+ids.length+" saved experiments.");
});
async function library(){
 resetMatched(true);$("savedView").hidden=true;
 const {items}=await request({action:"list"});
 $("library").replaceChildren();
 if(!items.length)text("library","No experiments yet.");
 for(const item of items){
  if(item.error){add($("library"),"p","A saved receipt needs review.");continue;}
  const pick=add($("library"),"div","");pick.className="pick";
  const check=add(pick,"input","");check.type="checkbox";check.value=item.id;
  check.setAttribute("aria-label","Compare "+item.name+" "+item.id.slice(0,10));
  check.onchange=()=>{resetMatched(true);$("savedView").hidden=true;};
  const b=add(pick,"button",item.name);
  b.disabled=busy;
  add(b,"small",item.start+" – "+item.end+" · "+item.count+" funds · "+item.id.slice(0,10));
  b.onclick=()=>task("Replaying saved inputs…",async()=>{
   const response=await request({action:"replay",id:item.id});display(response);
   note(response.can_run?"Exact replay verified.":"Exact replay verified. Check history to run a variation.");
  });
 }
}
library().catch(e=>note(e.message,true));

// The sector handoff uses a fixed eight-column, unquoted CSV.
$("sectorFile").onchange=async event=>{
 const file=event.target.files[0];
 $("sectorView").hidden=true;
 $("sectorGroup").replaceChildren();
 $("sectorRows").replaceChildren();
 if(!file)return;
 try{
  if(file.size>1000000)throw Error("Choose a summary smaller than 1 MB.");
  const [header,...lines]=(await file.text()).trim().split(/\r?\n/);
  if(event.target.files[0]!==file)return;
  if(header!=="model,start,end,fee_bp,cagr,drawdown,volatility,turnover"||!lines.length)
   throw Error("Use the eight-column sector summary.");
  const groups=new Map();
  const dateOK=d=>/^\d{4}-\d{2}-\d{2}$/.test(d)&&Number.isFinite(Date.parse(d))&&new Date(d).toISOString().slice(0,10)===d;
  for(const line of lines){
   const [model,start,end,...nums]=line.split(",");
   const [fee,cagr,dd,vol,turn]=nums.map(Number);
   if(!/^[A-Za-z0-9_ -]{1,64}$/.test(model)||!dateOK(start)||!dateOK(end)||start>=end||end>"2020-12-31"||
      nums.length!==5||nums.some(n=>!n.trim()||!Number.isFinite(Number(n)))||fee<0||dd<0||dd>1||vol<0||turn<0||cagr< -1)
    throw Error("Check the dates, discovery cutoff and numeric fields.");
   const key=start+" – "+end+" · "+fee+" bp";
   if(!groups.has(key))groups.set(key,new Map());
   const g=groups.get(key);
   if(g.has(model))throw Error("Repeated model in the same comparison.");
   g.set(model,{cagr,dd,vol,turn});
  }
  for(const [key,g] of groups){
   if(!g.has("SPY")||!g.has("equal"))throw Error("Each group needs SPY and equal weight.");
   $("sectorGroup").add(new Option(key,key));
  }
  const render=()=>{
   $("sectorRows").replaceChildren();
   const g=groups.get(value("sectorGroup"));
   for(const [name,a] of g){
    const gap=k=>name===k?"—":((a.cagr-g.get(k).cagr)*100).toFixed(2)+" pp";
    row("sectorRows",[name,pct(a.cagr),gap("SPY"),gap("equal"),pct(-a.dd),pct(a.vol),pct(a.turn)]);
   }
  };
  $("sectorGroup").onchange=render;render();
  $("sectorView").hidden=false;
  text("sectorStatus",lines.length+" imported rows · "+groups.size+" matched groups");
 }catch(e){text("sectorStatus",e.message);}
};

let snapshot=null,impactData=null,coverageSymbols=null;
const choices=new Map(), scenarios=mountScenarios($("scenarioPanel"));
let imported=null;
function refreshHistory(){
 const select=$("impactCandidate");
 const previous=select.value;
 for(const o of [...select.options])if(o.value==="imported")o.remove();
 if(imported)select.add(new Option("Imported · "+imported.model,"imported"));
 if(previous==="imported"&&imported)select.value=previous;
 $("historyFund").hidden=!imported||!coverageSymbols||$("results").hidden;
}
const showDecision=mountDecision($("decisionPanel")), showStress=mountStress($("stressPanel"));
function clearFunding(){
 impactData=null;scenarios.reset();$("impactView").hidden=true;clearSummary();
}
function clearSummary(){
 scenarios.select(null);showDecision(null);showStress(null);
 $("simulationLink").href="#period";
 text("simulationHeadline","Choose an experiment");text("simulationCaption","Compare a strategy with your holdings");
}
function showImpact(){
 clearSummary();
 $("impactRows").replaceChildren();text("sleeveRisk","");text("diversification","");$("historyBasis").hidden=true;
 if(!snapshot||!impactData){text("impactNote","Open a holdings CSV below and select a saved experiment.");return;}
 try{
  const input=$("impactPct");
  if(!input.checkValidity())throw Error("Enter a whole percentage from 0 to 100.");
  const candidate=value("impactCandidate")==="imported"?alignResearchPath(impactData,imported):choices.get(value("impactCandidate"));
  if(candidate&&(candidate.entry!==impactData.entry||candidate.strategy.length!==impactData.days.length||
      candidate.strategy.at(-1)!==candidate.ending_wealth))throw Error("Candidate path differs from comparison.");
  let paths;
  const {baseline:b,funded:f,overlap,correlation}=estimateImpact(snapshot,candidate?{...impactData,...candidate}:impactData,input.valueAsNumber/100,v=>{paths=v;});
  const risk=x=>x==null?"—":pct(x);
  if(candidate?.imported){
   if(input.valueAsNumber>0)f.cost=f.turnover=f.largest=null;
   $("historyBasis").hidden=false;
   text("historyBasis",(candidate.rebased?"History rebased at the entry close with one modeled entry fee. ":"Original net history from inception. ")+"Underlying trades and holdings are unavailable. Net performance includes embedded costs.");
  }
  const item={baseline:b,funded:f,weight:input.valueAsNumber,name:$("impactCandidate").selectedOptions[0].text};
  showStress(paths);showDecision(item);scenarios.select(item);
  $("simulationLink").href="#impactView";
  text("simulationHeadline",item.weight+"% allocation · "+((f.cagr-b.cagr)*100).toFixed(2)+" pp CAGR");
  text("simulationCaption",item.name+" · "+((b.drawdown-f.drawdown)*100).toFixed(2)+" pp drawdown reduction vs original · "+impactData.days[0]+" – "+paths.days.at(-1));
  const slope=f.marginalRisk==null?"—":(f.marginalRisk*(input.valueAsNumber===100?-1:1)).toFixed(3)+" pp";
  text("diversification","Daily correlation "+(correlation==null?"—":correlation.toFixed(3))+
       " · Weighted standalone volatility minus funded volatility "+(f.diversification==null?"—":(f.diversification*100).toFixed(2)+" pp")+
       " · Estimated volatility change for "+(input.valueAsNumber===100?"−1":"+1")+" pp in strategy weight "+slope);
  text("sleeveRisk","Entry overlap "+(candidate?.imported?"unavailable":pct(overlap))+" · Volatility from holdings "+risk(f.holdingsRisk)+" · From strategy "+risk(f.strategyRisk));
  for(const [name,a] of [["Holdings",b],["Funded",f]])
   row("impactRows",[name,money(a.end),pct(a.cagr),pct(-a.drawdown),risk(a.volatility),risk(a.largest),risk(a.turnover),a.cost==null?"—":money(a.cost)]);
  const pp=v=>(v*100).toFixed(2)+" pp";
  text("impactNote","Snapshot "+snapshot.as_of+(snapshot.as_of>impactData.days[0]?" · Uses later holdings and can introduce hindsight bias":"")+" · Hypothetical replay only · Ending change "+money(f.end-b.end)+" · CAGR change "+pp(f.cagr-b.cagr)+" · Drawdown improvement "+pp(b.drawdown-f.drawdown)+".");
 }catch(e){text("impactNote",e.message);}
}
$("impactPct").oninput=showImpact;
$("impactCandidate").onchange=showImpact;
$("impactOpen").onclick=()=>openFunding("");
function openFunding(model){return task("Loading experiment returns for local comparison…",async()=>{
 if(!snapshot||!updateCoverage(coverageSymbols)){
  $("holdingsPanel").scrollIntoView();note("Check holdings coverage before testing an allocation.");return;
 }
 $("impactCandidate").value=model;
 const current=snapshot;
 if(!impactData){
  const loaded=await request({action:"impact",id:activeId});
  if(snapshot!==current){note("Holdings changed. Choose the allocation again.");return;}
  impactData=loaded;
 }
 $("impactView").hidden=false;showImpact();$("impactView").scrollIntoView({block:"nearest"});note("Snapshot processed in this tab only.");
});}
$("combinations").onclick=()=>task("Comparing strategy rules on the same sessions…",async()=>{
 const d=await request({action:"combinations",id:activeId});
 $("comboRows").replaceChildren();
 const previous=value("impactCandidate");
 choices.clear();$("impactCandidate").replaceChildren(new Option("Saved strategy",""));
 for(const a of d.rows){
  row("comboRows",a.error?[a.model,a.error]:[a.model,money(a.ending_wealth),a.vs_reset==null?"—":money(a.vs_reset),pct(a.cagr),pct(-a.drawdown),pct(a.volatility),pct(a.turnover),money(a.cost)]);
  const cell=$("comboRows").lastElementChild.insertCell();
  if(a.funding&&coverageSymbols){
   choices.set(a.model,{...a.funding,ending_wealth:a.ending_wealth});
   $("impactCandidate").add(new Option(a.model,a.model));
   const button=add(cell,"button","Test allocation");button.setAttribute("aria-label","Test allocation for "+a.model);
   button.type="button";button.onclick=()=>openFunding(a.model);
  }else cell.textContent="—";
 }
 refreshHistory();
 if(previous==="imported"&&imported)$("impactCandidate").value=previous;
 if(choices.has(previous))$("impactCandidate").value=previous;
 if(!$("impactView").hidden)showImpact();
 text("comboNote","Same dates and fees · Strategies retain custom limits. Passive controls use their own weights. Loaded in "+d.load_seconds.toFixed(2)+" s · computed in "+d.compute_seconds.toFixed(2)+" s.");
 $("comboView").hidden=false;note("Historical comparisons complete.");
});
mountMenuStudy($("menuPanel"));
globalThis.mountLeaderboard($("leaderPanel"));
mountGold($("goldPanel"),request);
if ($("endpoints") && !$("endpoints").hidden) mountEndpoints($("endpoints"),request);
mountStockStudies($("stockStudiesPanel"));
globalThis.mountBreadth($("breadthPanel"));
const updateCoverage=globalThis.mountHoldings($("holdingsPanel"),data=>{
 text("snapshotHeadline",data?Object.keys(data.weights).filter(k=>k!=="CASH").length+" positions · "+pct(data.weights.CASH||0)+" cash":"Open a snapshot");
 text("snapshotCaption",data?"As of "+data.as_of:"Current weights and cash");
 resetMatched();snapshot=data;
 const local=document.getElementById("localStudio");
 if(local){local.snapshot=data;local.resetDesk?.();local.querySelector("[role=status]")?.replaceChildren();}
 scenarios.reset();updateCoverage(coverageSymbols);
 if(!data){$("impactView").hidden=true;impactData=null;}
 showImpact();
});

const importLedger=mountTracking($("trackingPanel"),v=>{
 text("accountHeadline",v?pct(v.twr)+" time-weighted":"Open valuations");
 text("accountCaption",v?v.start+" – "+v.end+" · "+pct(-v.drawdown)+" observed drawdown · longest gap "+v.longest+" days":"Time-weighted return and observed loss");
});
mountBroker($("brokerPanel"),updateCoverage.importCSV,importLedger);
mountHistories($("historiesPanel"),history=>{
 imported=history;if(!history)scenarios.reset();refreshHistory();
 if(!$("impactView").hidden)showImpact();
});
$("historyFund").onclick=()=>openFunding("imported");
