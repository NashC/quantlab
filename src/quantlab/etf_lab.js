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
 busy=state;
 $("period").disabled=state;$("setup").disabled=state||!panel;
 $("run").disabled=state||!canRun;
 for(const b of $("library").querySelectorAll("button"))b.disabled=state;
}
async function task(message,fn){
 if(busy)return;
 lock(true);note(message);
 try{await fn();}catch(e){note(e.message,true);$("status").scrollIntoView({block:"nearest"});}
 finally{lock(false);}
}
function stale(){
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
 text("coverage",(data.frozen?"Frozen · ":"")+data.funds.length+" eligible ETFs · "+
  data.publication.warnings+" with warnings · "+data.publication.vintage);
}
function loadPanel(data,symbols,benchmark){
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
 canRun=!!panel&&panel.window.start_year===+value("start").slice(0,4)&&panel.window.end_year===+value("end").slice(0,4)&&panel.active;
 if(!canRun)text("coverage","Recheck the full year range.");
 else coverage(panel);
 stale();lock(false);
};
$("frozen").onclick=()=>task("Verifying cached ETF returns, volume and eligibility…",async()=>{
 const reply=await request({action:"frozen"});
 $("start").value=reply.dates[0];$("end").value=reply.dates.at(-1);
 reply.active=true;canRun=true;
 loadPanel(reply,["SPY","QQQ","IWM","EFA","TLT","GLD"],"SPY");
 stale();note("Verified frozen sample. Six starter funds selected. Select all eligible ETFs to test the full universe.");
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
 const disabled=value("ranking")==="none";
 $("compare").disabled=disabled;
 $("limits").disabled=$("limits").hidden=disabled||!$("compare").checked;
}
$("experiment").oninput=e=>{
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
  if(top&&$("compare").checked)plan.risk={asset_cap:+value("asset_cap"),flagged_cap:+value("flagged_cap"),correlation:+value("correlation")};
  const response=await request({action:"run",plan});
  display(response);note("Saved locally. Repeating the same experiment reuses its receipt.");
  await library();
 });
};
function draw(){
 if(!series||$("results").hidden)return;
 const el=$("chart"),w=el.clientWidth,h=el.clientHeight,d=devicePixelRatio;
 el.width=w*d;el.height=h*d;
 const ctx=el.getContext("2d");ctx.scale(d,d);ctx.font="11px system-ui";
 const values=Object.values(series.wealth).flat(),low=Math.min(10000,...values)-1,high=Math.max(10000,...values)+1;
 const y=v=>14+(high-v)/(high-low)*(h-46);
 for(let i=0;i<=4;i++){
  const v=low+i*(high-low)/4;
  ctx.fillStyle="#445962";ctx.fillText("$"+Math.round(v).toLocaleString("en-US"),0,y(v)+4);
  ctx.strokeStyle="#d7e3e1";ctx.beginPath();ctx.moveTo(70,y(v));ctx.lineTo(w,y(v));ctx.stroke();
 }
 ctx.fillText(series.days[0],70,h-6);ctx.fillText(series.days.at(-1),w-66,h-6);
 for(const [k,path] of Object.entries(series.wealth).reverse()){
  ctx.strokeStyle=colors[k];ctx.lineWidth=k==="strategy"?2.5:1.5;
  ctx.setLineDash({strategy:[],reset:[6,3],hold:[2,3],benchmark:[9,3,2,3]}[k]);
  ctx.beginPath();path.forEach((v,i)=>ctx.lineTo(70+i*(w-71)/(path.length-1),y(v)));ctx.stroke();
 }
}
window.onresize=draw;
function row(id,values){
 const tr=add($(id),"tr","");
 values.forEach((v,i)=>add(tr,i?"td":"th",v));
}
function analysis(plan,comparison){
 $("compare").checked=!!plan.risk;
 for(const k of ["asset_cap","flagged_cap","correlation"])$(k).value=plan.risk?.[k]??(k==="correlation"?0:100);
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
function display({plan,result,id,catalog,can_run}){
 const s=plan.settings;
 canRun=can_run;catalog.active=canRun;
 for(const k of ["start","end","name"])$(k).value=plan[k];
 for(const k of [...numbers,"frequency","allocation"])$(k).value=s[k];
 $("ranking").value=s.top_n?s.ranking:"none";$("top_n").disabled=!s.top_n;$("top_n").value=s.top_n||1;
 loadPanel(catalog,plan.symbols,s.benchmark);
 analysis(plan,result.comparison);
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
 $("results").hidden=false;$("empty").hidden=true;series=result;draw();
 $("results").scrollIntoView({block:"nearest"});
}
async function library(){
 const {items}=await request({action:"list"});
 $("library").replaceChildren();
 if(!items.length)text("library","No experiments yet.");
 for(const item of items){
  if(item.error){add($("library"),"p","A saved receipt needs review.");continue;}
  const b=add($("library"),"button",item.name);
  b.disabled=busy;
  add(b,"small",item.start+" – "+item.end+" · "+item.count+" funds · "+item.id.slice(0,10));
  b.onclick=()=>task("Replaying saved inputs…",async()=>{
   const response=await request({action:"replay",id:item.id});display(response);
   note(response.can_run?"Exact replay verified.":"Exact replay verified. Check history to run a variation.");
  });
 }
}
library().catch(e=>note(e.message,true));
