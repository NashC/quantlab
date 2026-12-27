"use strict";
globalThis.goldReplay=function(packet,bp){
 const {days}=packet;
 if(days.length<2||days.at(-1)>"2020-12-31"||days.some((d,i)=>i&&d<=days[i-1]))throw Error("Invalid Gold calendar.");
 return packet.legs.map(leg=>{
  if(leg.reason)return {reason:leg.reason};
  const targets={},cashExits={},path=[];
  for(const [day,order] of Object.entries(leg.orders)){
   const keys=Object.keys(order.ids);
   if(!keys.length||order.signal>=day)throw Error("Invalid Gold signal.");
   const weights=order.weights??Object.fromEntries(keys.map(id=>[id,1/keys.length]));
   if(Object.keys(weights).length!==keys.length||keys.some(id=>!Number.isFinite(weights[id])||weights[id]<=0)||
      Math.abs(keys.reduce((sum,id)=>sum+weights[id],0)-1)>1e-10)throw Error("Invalid Gold target weights.");
   targets[day]=[order.signal,weights];
  }
  for(const e of leg.events){
   const events=cashExits[e.day]??={};
   if(e.id in events||!days.includes(e.day))throw Error("Invalid Gold exit.");
   events[e.id]=e.cash/e.price;
  }
  const net=replayTargets({days,columns:leg.values,cashExits},targets,"strict",bp,path,true);
  if(net.reason)return net;
  if(path.length!==days.length||!path.every(x=>Number.isFinite(x)&&x>0))throw Error("Unreconciled account path.");
  return {...net,path};
 });
};

globalThis.goldRiskStats=function(path){
 let prior=1,mean=0,m2=0,worst=null;
 for(const [i,value] of path.entries()){
  const r=value/prior-1,delta=r-mean;
  mean+=delta/(i+1);m2+=delta*(r-mean);prior=value;
  if(i>=251)worst=Math.min(worst??Infinity,value/(i===251?1:path[i-252])-1);
 }
 const sharpe=m2>0&&path.length>1?mean*Math.sqrt(252*(path.length-1)/m2):null;
 return {sharpe,worst};
};
globalThis.mountGold=function(root,request){
 const el=(tag,value,parent=root)=>{
  const node=document.createElement(tag);node.textContent=value;parent.append(node);return node;
 };
 const names={momentum_63:"Momentum · 63 sessions",momentum_126:"Momentum · 126 sessions",
  momentum_252:"Momentum · 252 sessions",volatility_63:"Low volatility · 63 sessions",
  reversal_63:"Reversal · 63 sessions",reversal_126:"Reversal · 126 sessions",reversal_252:"Reversal · 252 sessions",
  equal:"Equal eligible universe",inverse_volatility:"Inverse volatility",risk_parity:"Risk parity"};
 const ruleName=p=>names[p.rule]+(p.weighting?" · "+names[p.weighting]:"");
 const limits=p=>[p.min_adv?"Minimum daily value "+p.min_adv+" "+p.currency:"",p.max_vol_pct?"Volatility ≤ "+p.max_vol_pct+"%":""].filter(Boolean).join(" · ");
 el("summary","Gold backtests · 2011–2020");
 el("p","Monthly Gold signals use 252 prior local sessions. Orders require a traded close on the scheduled fill date. There is no substitution or forward filling. Missing prices block the run. Historical directories can contain later information and incomplete delisted coverage.");
 el("p","Retrospective discovery only. Leveraged and inverse ETFs can enter the rankings. Quote amounts use local units. Results omit FX, taxes and market impact.");
 const tierName=p=>p.tier==="silver"?"Silver":p.estimate?"Estimated exits":reviewed?"Reviewed":"Gold";
 const status=el("p","");status.setAttribute("role","status");
 const form=el("form",""),grid=el("div","",form),fields={};
 grid.className="grid";form.hidden=true;
 const output=el("div","");
 const library=el("details","");
 const title=el("summary","Experiment library · 0 runs",library);
 el("p","Completed runs stay here for this session. Save JSON and use Replay to restore a run after restarting. Groups share the same snapshot, control, dates, basket, costs and other settings. Only the strategy varies.",library);
 const saved=el("div","",library);
 const saveStatus=el("p","",library);
 saveStatus.setAttribute("role","status");
 let persistent=false;
 function savedList(items){
  saved.replaceChildren();
  for(const {encoded,check} of items){
   const p=JSON.parse(encoded);
   if(experiments.has(check))continue;
   const label=[tierName(p),p.market,p.asset,p.start+"–"+p.end,ruleName(p),limits(p),p.bp+" bp",check.slice(0,10)].join(" · ");
   const b=el("button","Restore and verify · "+label,saved);
   b.onclick=()=>launch(p,check);
  }
 }
 async function remember(receipt){
  saveStatus.textContent="Saving recipe…";
  try{
   const reply=await request({action:"gold_save",snapshot,check:receipt.check,plan:receipt.report.plan});
   savedList(reply.items);
   saveStatus.textContent="Saved locally · "+reply.items.length+" recipes on this snapshot";
  }catch(e){saveStatus.textContent="Autosave failed. Export JSON before closing. "+e.message;}
 }
 const search=el("input","",el("label","Find a Gold experiment",library));
 search.type="search";
 const rank=el("select","",el("label","Rank verified strategies within each comparison",library));
 rank.add(new Option("Net growth · highest first","cagr"));
 rank.add(new Option("Drawdown · lowest first","drawdown"));
 rank.add(new Option("Turnover · lowest first","turnover"));
 rank.add(new Option("Volatility · lowest first","volatility"));
 rank.add(new Option("Sharpe · highest first (zero cash rate)","sharpe"));
 rank.onchange=refresh;
 function metrics(parent,accounts,labels){
  const box=el("div","",parent);box.className="grid";
  for(const [key,name] of [["cagr","Net CAGR"],["volatility","Volatility"],["drawdown","Drawdown depth"],["turnover","Annual turnover"]]){
   const tile=el("div","",box);el("strong",name,tile);
   const values=accounts.map(a=>a[key]*100);
   const ceiling=Math.max(1,...values.map(Math.abs));
   values.forEach((v,i)=>{
    const line=el("div",labels[i]+" · "+v.toFixed(2)+"%",tile);
    const track=el("div","",line);
    Object.assign(track.style,{height:"8px",background:"#dde6e9",position:"relative",margin:"3px 0 10px"});
    const bar=el("div","",track),signed=key==="cagr";
    if(signed){
     const zero=el("div","",track);
     Object.assign(zero.style,{position:"absolute",left:"50%",width:"1px",height:"100%",background:"#395268"});
    }
    const width=Math.abs(v)/ceiling*(signed?50:100);
    Object.assign(bar.style,{position:"absolute",height:"100%",left:(signed?50-(v<0?width:0):0)+"%",width:width+"%",background:i?"#b24b1e":"#087166"});
   });
  }
 }
 function chart(row,a,b,days){
  const details=el("details","",row);
  el("summary","Explore account paths",details);
  const canvas=el("canvas","",details);
  canvas.width=720;canvas.height=170;canvas.style.width="100%";
  canvas.setAttribute("aria-label","Growth of 10,000. Teal strategy and orange control");
  const slider=el("input","",el("label","Trading session",details));
  Object.assign(slider,{type:"range",min:1,max:a.path.length,value:a.path.length});
  const caption=el("p","",details);
  const max=Math.max(...a.path,...b.path,1),min=Math.min(...a.path,...b.path,1);
  function plot(){
   const ctx=canvas.getContext("2d"),i=+slider.value-1;
   ctx.clearRect(0,0,720,170);
   const x=j=>5+710*j/(a.path.length-1);
   for(const [path,color] of [[b.path,"#b24b1e"],[a.path,"#087166"]]){
    ctx.beginPath();ctx.lineWidth=2;ctx.strokeStyle=color;
    path.forEach((v,j)=>ctx.lineTo(x(j),160-150*(v-min)/(max-min||1)));ctx.stroke();
   }
   ctx.fillStyle="#465569";ctx.fillRect(x(i),0,1,170);
   caption.textContent="Session "+(i+1)+" · Strategy "+(10000*a.path[i]).toFixed(2)+" · Control "+(10000*b.path[i]).toFixed(2)+" · "+days[i];
  }
  slider.oninput=plot;details.ontoggle=()=>{if(details.open)plot();};
 }
 const results=el("div","",library),experiments=new Map();
 function loadPlan(p){
  market.value=p.market;scopeOptions(p.asset+"|"+p.currency);
  for(const [key,node] of Object.entries(fields))if(key!=="scope"){
   if(node.type==="checkbox")node.checked=p[key];else node.value=p[key]??(key==="cap"?100:key==="weighting"?"equal":"");
  }
  showBenchmark();
  tier.value=p.international&&p.market==="SA"?"dividends":p.tier||"gold";
  restrictions();
  showWeights();
 }
 function comparisonChart(box,items){
  if(items.length<2)return;
  const panel=el("details","",box);box.insertBefore(panel,box.children[1]);
  el("summary","Compare wealth and underwater periods",panel);
  const days=items[0].days;
  if(items.some(r=>r.days.length!==days.length||r.days.some((d,i)=>days[i]!==d))){
   el("p","Different trading calendars. Comparison withheld.",panel);return;
  }
  const series=items.map(r=>[ruleName(r.report.plan)+" · "+r.check.slice(0,6),r.report.accounts[0].path]);
  series.unshift(["Control · "+names[items[0].report.plan.control],items[0].report.accounts[1].path]);
  const mode=el("select","",el("label","Portfolio chart",panel));
  mode.add(new Option("Cumulative wealth","wealth"));mode.add(new Option("Underwater · % below peak","loss"));
  const canvas=el("canvas","",panel);canvas.width=800;canvas.height=260;canvas.style.width="100%";
  const cursor=el("input","",el("label","Comparison session",panel));
  Object.assign(cursor,{type:"range",min:1,max:days.length,value:days.length});
  const legend=el("div","",panel);
  const lines=series.map(([label,path],i)=>{
   let peak=1;
   return {label,color:i?"hsl("+((i*137)%360)+",72%,34%)":"#344358",
    wealth:path.map(v=>10000*v),loss:path.map(v=>{peak=Math.max(peak,v);return 100*(v/peak-1);})};
  });
  function plot(){
   const k=mode.value,t=+cursor.value-1;
   const lo=Math.min(k==="loss"?0:10000,...lines.map(r=>Math.min(...r[k])));
   const hi=Math.max(k==="loss"?0:10000,...lines.map(r=>Math.max(...r[k])));
   const ctx=canvas.getContext("2d"),x=i=>70+720*i/(days.length-1),y=v=>235-220*(v-lo)/(hi-lo||1);
   ctx.clearRect(0,0,800,260);ctx.font="15px system-ui";ctx.fillStyle="#344358";
   ctx.fillText(hi.toFixed(1),0,19);ctx.fillText(lo.toFixed(1),0,238);
   ctx.fillRect(x(t),5,1,235);legend.replaceChildren();el("strong",days[t],legend);
   for(const r of lines){
    ctx.beginPath();ctx.lineWidth=2;ctx.strokeStyle=r.color;
    r[k].forEach((v,i)=>ctx.lineTo(x(i),y(v)));ctx.stroke();
    const line=el("div",r.label+" · "+r[k][t].toFixed(2)+(k==="loss"?"%":" "+items[0].report.plan.currency),legend);
    line.style.borderLeft="6px solid "+r.color;line.style.paddingLeft="8px";
   }
  }
  cursor.oninput=mode.onchange=plot;panel.ontoggle=()=>{if(panel.open)plot();};
 }
 function refresh(){
  results.replaceChildren();
  title.textContent="Experiment library · "+experiments.size+(experiments.size===1?" run":" runs");
  const groups=new Map(),series=new Map();
  const score=r=>rank.value==="sharpe"?r.risk.sharpe:r.report.accounts[0][rank.value];
  const sorted=[...experiments].sort(([,a],[,b])=>{
   const x=score(a),y=score(b);
   return x==null?Number(y!=null):y==null?-1:(["cagr","sharpe"].includes(rank.value)?-1:1)*(x-y);
  });
  for(const [id,receipt] of sorted){
   const p=receipt.report.plan;
   const key=JSON.stringify(Object.keys(p).sort().filter(k=>!["rule","weights","cap","weighting"].includes(k)).map(k=>
    [k,k==="symbols"?[...new Set(p.symbols.toUpperCase().split(/[,\s]+/).filter(Boolean))].sort():p[k]]));
   const desc=[tierName(p),p.market,p.asset,p.currency,p.start+"–"+p.end,p.frequency,p.bp+" bp",(p.flexible?"up to ":"")+p.count+" positions",p.symbols||"all tickers",limits(p),p.members?"historical members":"",p.unique?"unique line":"",p.estimate?"estimated exits":"strict exits","vs "+names[p.control],p.benchmark_symbols].filter(Boolean).join(" · ");
   if(![desc,ruleName(p),id].join(" ").toLowerCase().includes(search.value.trim().toLowerCase()))continue;
   if(!groups.has(key)){
    const box=el("article","",results);el("strong",desc,box);groups.set(key,box);
   }
   const box=groups.get(key),[a,b]=receipt.report.accounts;
   if(!series.has(box))series.set(box,[]);
   series.get(box).push(receipt);
   const row=el("div","",box);
   const current=score(receipt);
   const number=Number(box.dataset.total||0)+1;
   if(Number(box.dataset.previous)!==current)box.dataset.place=number;
   box.dataset.previous=current;box.dataset.total=number;
   el("p",(current==null?"Unranked":"#"+box.dataset.place)+" · "+ruleName(p)+" · "+id.slice(0,10)+" · Net CAGR "+(100*a.cagr).toFixed(2)+"% · Drawdown "+(-100*a.drawdown).toFixed(2)+"% · Turnover "+(100*a.turnover).toFixed(2)+"% · End vs control "+(10000*(a.nav-b.nav)).toFixed(2)+" "+p.currency,row);
   const {sharpe,worst}=receipt.risk;
   el("p","Sharpe (zero cash rate) "+(sharpe==null?"unavailable":sharpe.toFixed(2))+" · Worst 252 sessions "+(worst==null?"insufficient history":(worst*100).toFixed(2)+"%"),row);
   if(p.weights)el("p",p.symbols+" · "+p.weights+" (%) · cap "+p.cap+"%",row);
   const breakdown=el("details","",row);
   el("summary","Risk, return and trading comparison",breakdown);
   metrics(breakdown,[a,b],["Strategy","Control"]);
   chart(row,a,b,receipt.days);
   el("button","Duplicate settings",row).onclick=()=>{clear();loadPlan(p);market.focus();status.textContent="Settings copied. Edit and run a new comparison.";};
   el("button","Verify replay",row).onclick=()=>launch(p,id);
   el("button","Export JSON",row).onclick=()=>downloadFundReport({check:receipt.check,report:receipt.report});
  }
  for(const [box,items] of series)comparisonChart(box,items);
  if(!groups.size)el("p","No matching experiments. Run a comparison or replay a saved JSON file.",results);
 }
 search.oninput=refresh;refresh();
 let snapshot,markets,presets,reviewed,version=0;
 function field(key,title,type,initial){
  const label=el("label",title,grid);
  const control=fields[key]=el(type==="select"?"select":"input","",label);
  if(type!=="select")control.type=type;
  if(type==="checkbox")control.style.width="auto";
  if(initial!=null)control.value=initial;
  return control;
 }
 function options(node,values,selected){
  node.replaceChildren(...Object.entries(values).map(([k,v])=>new Option(v,k)));
  if(Object.hasOwn(values,selected))node.value=selected;
 }
 const silverMarkets=new Set(["US","TO"]);
 let world={};
 const tierLabel=el("label","Data tier",grid);
 tierLabel.hidden=true;
 const tier=el("select","",tierLabel);
 options(tier,{gold:"Gold · strict prices",silver:"Silver · exploratory dividends"},"gold");
 const tierNote=el("p","",form);
 const market=field("market","Gold market","select"),scope=field("scope","Instrument and quote currency","select");
 const start=field("start","First year","number",2020),end=field("end","Last year","number",2020);
 for(const node of [start,end])Object.assign(node,{min:2011,max:2020,required:true});
 options(field("rule","Gold strategy","select"),names,"momentum_63");
 names.custom="Custom weights";
 fields.rule.add(new Option(names.custom,"custom"));
 options(field("control","Gold comparison","select"),Object.fromEntries(Object.entries(names).filter(([k])=>k!=="custom")),"volatility_63");
 names.passive="Fixed equal-weight benchmark";
 fields.control.add(new Option(names.passive,"passive"));
 const benchmark=field("benchmark_symbols","Benchmark tickers · same market, asset and currency","text");
 benchmark.maxLength=1200;
 function showBenchmark(){
  const passive=fields.control.value==="passive";
  benchmark.disabled=!passive;
  benchmark.required=passive;
  benchmark.parentNode.hidden=!passive;
 }
 fields.control.onchange=showBenchmark;
 showBenchmark();
 Object.assign(field("count","Positions per ranked rule","number",3),{min:1,max:50,required:true});
 options(field("frequency","Gold schedule","select"),{monthly:"Monthly",quarterly:"Quarterly"});
 Object.assign(field("bp","Trading cost per side (bp)","number",5),{min:0,max:100,step:"any",required:true});
 field("symbols","Optional tickers, separated by spaces","text").maxLength=1200;
 const weighting=field("weighting","Ranked position weights","select");
 options(weighting,{equal:"Equal weights",inverse_volatility:"Inverse volatility",risk_parity:"Risk parity"});
 for(const [key,title] of [["min_adv","Minimum 63-session average daily traded value (local)"],["max_vol_pct","Maximum annualized 63-session volatility (%)"]])
  Object.assign(field(key,title,"number"),{min:0,step:"any",placeholder:"No limit"});
 function resetFilters(){weighting.value="equal";fields.min_adv.value=fields.max_vol_pct.value="";}
 const weights=field("weights","Target percentages in ticker order · total 100","text");
 const cap=field("cap","Maximum target per position (%)","number",100);
 Object.assign(cap,{min:0.000001,max:100,step:"any"});
 const allocationPreview=el("p","",grid);
 allocationPreview.setAttribute("aria-live","polite");
 function previewAllocation(){
  allocationPreview.hidden=fields.rule.value!=="custom";
  const tokens=x=>x.trim().split(/[,\s]+/).filter(Boolean);
  const symbols=tokens(fields.symbols.value.toUpperCase()),parts=tokens(weights.value);
  allocationPreview.textContent=symbols.length&&symbols.length===parts.length?
   symbols.map((name,i)=>name+" "+parts[i]+"%").join(" · "):
   "Enter one percentage per ticker. Every ticker must qualify at every rebalance.";
 }
 weights.oninput=previewAllocation;
 fields.symbols.oninput=()=>{weights.value="";previewAllocation();};
 function showWeights(){
  weighting.disabled=!/^(momentum|reversal|volatility)_/.test(fields.rule.value);
  weighting.parentNode.hidden=weighting.disabled;
  if(weighting.disabled)weighting.value="equal";
  previewAllocation();
  for(const n of [weights,cap]){
   n.disabled=fields.rule.value!=="custom";n.required=!n.disabled;n.parentNode.hidden=n.disabled;
  }
 }
 fields.rule.addEventListener("change",showWeights);showWeights();
 field("unique","Require a single identified ISIN line worldwide ","checkbox");
 field("flexible","Allow fewer positions when the eligible pool is smaller ","checkbox");
 fields.flexible.onchange=()=>{if(fields.flexible.checked)fields.unique.checked=true;restrictions();};
 el("p","Flexible sizing uses two equal-weight ranked rules and unique listings. The count is a cap at each rebalance. Empty selections, missing trades and unresolved exits still block a run.",form);
 field("members","Historical US stock members only ","checkbox");
 field("estimate","Scenario · estimate US cash acquisitions ","checkbox");
 el("p","A fixed benchmark holds every listed benchmark ticker at equal weights and rebalances on the same dates. An unavailable ticker blocks the comparison. Momentum buys the strongest returns. Reversal buys the weakest. Position count applies to those rules and low volatility. Equal weighting uses the full eligible set. Standalone inverse volatility and risk parity use all eligible basket names, up to 50, with 63 prior sessions. Eligibility limits apply to both portfolios. Leave blank for no limit. Ranked weights apply only to selected positions. Risk parity shrinks covariance 10% toward its diagonal.",form);
 el("p","Delisted names remain eligible on their historical dates. Cash-review flags are excluded. The optional scenario converts matched all-cash terms on the first missing session at or after effectiveness. It assumes immediate liquidity. Payment dates are unverified. Other unresolved exits still block results.",form);
 const inspect=el("button","Check signal coverage",form);inspect.type="button";
 inspect.onclick=async()=>{
  if(!form.reportValidity())return;
  clear();const id=version;
  status.textContent="Checking historical eligibility…";
  try{
   const data=await request({action:"gold_coverage",plan:plan(),snapshot});
   if(id!==version)return;
   if(data.snapshot!==snapshot)throw Error("Snapshot changed.");
   const missing=data.dates.filter(r=>r[2].length);
   const counts=data.dates.map(r=>r[1]);
   status.textContent=data.dates.length+" decisions · "+Math.min(...counts)+"–"+Math.max(...counts)+" eligible per decision";
   if(missing.length)el("strong",missing.length+" dates lack requested tickers. "+(fields.rule.value==="custom"?"Custom weights require the full basket. This comparison will be blocked.":"Both rules use the eligible subset on each date."),output);
   el("p","Signal eligibility only. A trade, holding price or exit can still fail. No future prices enter selection.",output);
   const box=el("details","",output);el("summary","Dated signal coverage",box);
   for(const [day,n,gaps] of data.dates)el("p",day+" · "+n+" eligible"+(gaps.length?" · Missing "+gaps.join(", "):""),box);
  }catch(e){if(id===version)status.textContent=e.message;}
 };
 const run=el("button","Run Gold comparison",form);run.className="primary";
 const file=el("input","",el("label","Replay Gold result JSON",form));file.type="file";file.accept=".json";
 function scopeOptions(value){
  options(scope,Object.fromEntries(markets[market.value].map(([a,c,s,e])=>[a+"|"+c,a+" · "+c+" · "+s+"–"+e])),value);
  restrictions();
 }
 function restrictions(){
  const supported=silverMarkets.has(market.value);
  tier.options[1].disabled=!supported;
  tier.options[1].textContent=market.value==="SA"?"Silver · B3 exchange prices":"Silver · exploratory dividends";
  if(tier.options[2])tier.options[2].disabled=market.value!=="SA";
  const silver=tier.value==="silver"||tier.value==="dividends";
  fields.unique.disabled=silver||fields.flexible.checked;
  if(silver){
   fields.unique.checked=true;
   fields.estimate.checked=false;
  }
  run.textContent=silver?"Run Silver comparison":"Run Gold comparison";
  if(!tierLabel.hidden){
   tierNote.textContent=!silver?"Gold · Strict prices only. Choose Silver to test supplemental evidence.":world[market.value]&&(market.value!=="SA"||tier.value==="dividends")
    ? "Silver dividends · "+world[market.value]+" supported monthly holding paths across this market. Strict trading prices required. No exchange price repairs."
    : market.value==="SA"&&supported
    ? "Brazil · Silver tests B3 exchange closes inside verified holding intervals. Trading dates and terminal valuations always require strict prices."
    : silver
    ? "Silver · Exploratory only. Both portfolios can use validated dividend returns between trades. Unique listings and strict exits are required. Gold prices still determine every trade."
    : "Gold · Strict prices only. Silver requires the unique-line filter and turns off estimated exits.";
  }
  for(const node of [fields.members,fields.estimate]){
   node.disabled=(silver&&node===fields.estimate)||market.value!=="US"||!scope.value.startsWith("Common Stock|");
   if(node.disabled)node.checked=false;
  }
 }
 tier.onchange=()=>{clear();restrictions();};
 market.onchange=()=>{
  clear();
  const reset=tier.value==="silver"&&!silverMarkets.has(market.value)||tier.value==="dividends"&&market.value!=="SA";
  if(reset)tier.value="gold";
  scopeOptions(market.value==="TO"?"ETF|CAD":"ETF|USD");
  if(reset)status.textContent="Previous evidence unavailable here. Gold is selected.";
 };scope.onchange=restrictions;
 function intervalPanel(worldPilot=false,cohort=""){
  const box=el("details","");
  box.id=cohort?cohort+"Intervals":worldPilot?"marketIntervals":"intervalPilot";
  root.insertBefore(box,form);
  el("summary",cohort==="global"?"Expanded intervals · 227 experimental comparisons":cohort==="swiss"?"Swiss cash sensitivity · 16 comparisons":worldPilot?"International intervals · 48 experimental comparisons":"Interval backtests · 32 experimental comparisons",box);
  el("p","Separate from Gold and Silver. At least one leg lacks daily coverage. These fixed selections use observed prices across holding gaps. No daily volatility or drawdown estimates.",box);
  el("p",cohort==="global"?"227 of 498 candidates across the international grid. Includes the original 48. Strict execution dates and unchanged zero-volume marks only.":cohort==="swiss"?"Additional Swiss experiments using three archive distributions. Cash at either strict anchor remains in the strict return. Only a distribution inside the gap enters the interval return. Independent issuer confirmation is pending.":worldPilot?"63-session momentum vs low volatility · equal weights · 48 of 157 blocked comparisons. Switzerland 29/45, Xetra 5/42, London 0/38, Korea 14/32. London remains blocked because prices changed with zero volume.":"63-session momentum vs 63-session low volatility · equal weights · US and Toronto · 32 of 55 gap candidates from 328 comparisons. The other 23 remain blocked.",box);
  const controls=el("div","",box);
  controls.className="grid";
  const pick=el("select","",el("label","Interval configuration",controls));
  pick.style.maxWidth="100%";
  const cost=el("input","",el("label","Interval cost (bp per side)",controls));
  Object.assign(cost,{type:"number",min:"0",max:"100",step:"1",value:"5"});
  const result=el("div","",box);
  result.setAttribute("aria-live","polite");
  let rows,loading=false,cash=[];
  function show(){
   result.replaceChildren();
   if(!rows)return;
   const bp=cost.valueAsNumber;
   if(!Number.isInteger(bp)||bp<0||bp>100){
    el("p","Enter whole basis points from 0 to 100.",result);
    return;
   }
   const row=rows[pick.selectedIndex];
   const returns=row.legs.map(leg=>{
    const days=[leg.path[0].start],columns={},orders={};
    leg.path.forEach(({start,end,holdings},i)=>{
     if(days[i]!==start||start>=end)throw Error("Invalid interval calendar.");
     days.push(end);
     const weights={};
     for(const [id,,multiple] of holdings){
      const series=columns[id]??=[];
      series[i]??=0;
      series[i+1]=multiple-1;
      weights[id]=1/holdings.length;
     }
     orders[start]=[null,weights];
    });
    const values=[];
    const replay=replayTargets({days,columns},orders,"strict",bp,values);
    if(bp===5&&(values.length!==days.length||Math.abs(values[0]+leg.path[0].cost-1)>1e-9||
      leg.path.some((step,i)=>Math.abs(values[i+1]+(leg.path[i+1]?.cost??0)-step.nav)>1e-9)))
     throw Error("Interval path mismatch.");
    if(replay.reason||!Number.isFinite(replay.nav)||bp===5&&["fees","turnover","nav"].some(k=>Math.abs(replay[k]-leg[k])>1e-9))
     throw Error("Interval replay mismatch.");
    return replay;
   });
   const pct=v=>(100*v).toFixed(2)+"%";
   const path=row.legs[0].path;
   el("p",path[0].start+" to "+path.at(-1).end+" · "+bp+" bp per side · terminal mark without sale",result);
   returns.forEach((v,i)=>el("p",(i?"Low volatility":"Momentum")+" · net "+pct(v.nav-1)+" · fees "+pct(v.fees)+" of starting capital · annual turnover "+pct(v.turnover),result));
   el("p","Momentum minus low volatility · "+((returns[0].nav-returns[1].nav)*100).toFixed(2)+" percentage points",result);
   if(cohort==="swiss"){
    for(const x of cash)if(row.intervals.some(([k,a,b])=>k===x.id&&a===x.start&&b===x.stop))
     el("p",x.day+" · "+x.amount+" "+row.plan.currency+" · "+(x.inside?"inside interval":"strict anchor"),result);
   }
   const gaps=el("details","",result);
   el("summary","Holding intervals used · "+row.intervals.length,gaps);
   for(const [id,a,b,route,factor] of row.intervals)
    el("p",id+" · "+a+" to "+b+" · "+(route==="missing"?"absent sessions":"unchanged zero-volume marks")+" · "+pct(factor-1),gaps);
  }
  function refresh(){
   try{show();}catch(e){result.textContent=e.message;}
  }
  pick.onchange=cost.oninput=refresh;
  box.ontoggle=async()=>{
   if(!box.open||rows||loading)return;
   loading=true;
   result.textContent="Loading interval evidence…";
   try{
    const packet=await request({action:"gold_intervals",snapshot,...(worldPilot?{international:true}:{}),...(cohort?{cohort}:{})});
    rows=packet.results;cash=packet.cash||[];
    pick.replaceChildren();
    for(const {plan:p} of rows)
     pick.add(new Option([p.market,p.currency,p.asset,p.start,p.frequency,"top "+p.count].join(" · ")));
    refresh();
   }catch(e){result.textContent="Interval evidence unavailable. Reload the Lab.";}finally{loading=false;}
  };
 }
 root.ontoggle=async()=>{
  if(!root.open||markets)return;
  status.textContent="Opening local Gold catalog…";
  try{
   const catalog=await request({action:"gold_catalog"});
   ({snapshot,markets,presets,reviewed}=catalog);
   if(catalog.marketIntervals)intervalPanel(true);
   if(catalog.intervalAvailable)intervalPanel();
   if(catalog.globalIntervals)intervalPanel(true,"global");
   if(catalog.swissIntervals)intervalPanel(true,"swiss");
   if(catalog.intervalError)el("p",catalog.intervalError);
   if(catalog.silverRelease){
    if(catalog.exchangeRelease)silverMarkets.add("SA");
    world=catalog.international||{};
    for(const m of Object.keys(world))if(m!=="SA")silverMarkets.add(m);
    if(world.SA)tier.add(new Option("Silver · Brazil dividends only","dividends"));
    if(catalog.internationalError)el("p",catalog.internationalError);
    tierLabel.hidden=false;
    root.querySelector("summary").textContent="Gold and Silver backtests · 2011–2020";
    file.parentNode.firstChild.textContent="Replay Gold or Silver result JSON";
    const examples=el("div","",form);
    form.insertBefore(examples,grid);
    if(catalog.worldCoverage){
     const w=catalog.worldCoverage;
     const panel=el("details","",examples);
     panel.id="worldCoverage";
     el("summary","International coverage · 512 of 3,624 comparisons",panel);
     el("p","Frozen 2011–2020 grid across 23 markets. Gold completed 366 pairs. Silver dividends added 146. Holdings alone block 827 pairs. Another 2,285 face eligibility, trading or exit issues.",panel);
     const pick=el("select","",el("label","Coverage market",panel));
     pick.add(new Option("All markets",""));
     for(const [m] of w.venues)pick.add(new Option(m,m));
     const all=el("input","",el("label","Show all evidence groups",panel));
     all.type="checkbox";all.style.width="auto";
     const summary=el("div","",panel);
     all.onchange=pick.onchange=()=>{
      summary.replaceChildren();
      const filtered=rows=>rows.filter(r=>!pick.value||r[0]===pick.value);
      const venues=filtered(w.venues);
      const totals=venues.reduce((a,r)=>a.map((x,i)=>x+r[i+1]),[0,0,0,0,0,0,0]);
      el("p",totals[0]+" tested · "+totals[1]+" Gold · "+totals[2]+" with Silver · "+totals[3]+" blocked · "+totals[4]+" holding only",summary);
      el("p","Single-venue listing simulation · "+totals[5]+" gained · "+totals[6]+" lost. Global listing protection stays on.",summary);
      el("strong","Highest potential by evidence group",summary);
      el("p","Upper bounds if every listed gap passes. No new trading permissions.",summary);
      const groups=filtered(w.queue);
      const queue=all.checked?groups:groups.slice(0,10);
      if(groups.length)el("p","Showing "+queue.length+" of "+groups.length+" groups. A listing session can appear in multiple groups.",summary);
      if(!queue.length)el("p","No holding-only cases.",summary);
      for(const [m,why,pairs,marks] of queue)
       el("p",m+" · "+why+" · up to "+pairs+" pairs · "+marks+" listing sessions",summary);
     };
     pick.onchange();
    }
    if(catalog.worldPlans?.length){
     const plans=catalog.worldPlans;
     const label=el("label","International Silver examples",examples);
     const choose=el("select","",label);
     choose.style.maxWidth="100%";
     choose.add(new Option("Choose a comparison…",""));
     plans.forEach((p,i)=>choose.add(new Option([p.market,p.currency,p.asset,p.start,p.frequency,"top "+p.count].join(" · "),String(i))));
     el("p",plans.length+" available here. Across 23 markets, dividend evidence completed 146 additional pairs out of 3,624 tested. Examples are listed by market and configuration.",examples);
     choose.onchange=()=>{
      if(!choose.value)return;
      clear();
      loadPlan(plans[Number(choose.value)]);
      choose.value="";
      status.textContent="International example loaded. Run Silver to compare both accounts.";
     };
    }
    el("p","Try a matched comparison · 63-session momentum vs low volatility, 5 bp per side.",examples);
    for(const [venue,asset,unit,year,freq,count,title] of [
      ["US","ETF","USD",2019,"quarterly",3,"Load Silver example · US ETFs 2019"],
      ["TO","Common Stock","CAD",2013,"monthly",1,"Load Silver example · Toronto 2013"]]){
    const example=el("button",title,examples);
    example.type="button";
    example.onclick=()=>{
     clear();
     loadPlan({market:venue,asset,currency:unit,start:year,end:year,
       frequency:freq,rule:"momentum_63",control:"volatility_63",count,bp:5,
       symbols:"",members:false,unique:true,estimate:false,tier:"silver"});
     status.textContent="Example loaded. Run to compare identical Gold and Silver settings.";
    };
    }
   }else if(catalog.silverError)tierNote.textContent=catalog.silverError;
   if(catalog.inventoryAvailable){
    const panel=el("details","");
    panel.id="marketInventory";root.insertBefore(panel,form);
    el("summary","Explore markets and data quality",panel);
    el("p","Frozen signals through 2020. Select a market to load a whole-universe comparison. Price checks are retrospective and never determine the rankings.",panel);
    const scan=el("button","Scan cached markets",panel);
    const note=el("p","",panel),body=el("div","",panel);
    scan.onclick=async()=>{
     scan.disabled=true;body.replaceChildren();note.textContent="Checking local files and matching trading sessions…";
     try{
      const data=await request({action:"gold_inventory",snapshot});
      const n=x=>x.toLocaleString("en-US"),t=data.totals;
      note.textContent=data.markets.length+" markets · "+n(t.eligible_listings)+" of "+n(t.listings)+" listings eligible at least once · "+data.seconds.toFixed(2)+" s · "+data.release.slice(0,12);
      el("p",n(t.eligible)+" of "+n(t.observed)+" observed listing-months passed the signal screen. "+n(t.priced)+" had a strict fill price. A priced fill alone cannot establish a complete backtest.",body);
      if(t.complete!==undefined)el("p",n(t.complete)+" complete one-month paths. First failures · "+n(t.entry)+" entry · "+n(t.holding)+" holding · "+n(t.boundary)+" boundary · "+n(t.ended)+" history ended.",body);
      if(data.absent.length)el("p","Unavailable local tapes · "+data.absent.join(", "),body);
      if(!data.markets.length)return;
      const select=(title,choices)=>{
       const s=el("select","",el("label",title,body));
       for(const [label,value] of choices)s.add(new Option(label,value));
       return s;
      };
      const venue=select("Coverage market",data.markets.map(r=>[r.market+" · "+n(r.listings)+" listings",r.market]));
      const group=select("Coverage asset and currency",[]);
      const year=select("Coverage year",[]);
      const detail=el("div","",body),use=el("button","Use this universe",body);
      const current=()=>data.markets.find(r=>r.market===venue.value);
      const rows=()=>current().months.filter(m=>m.asset+"|"+m.currency===group.value);
      function render(){
       const months=rows().filter(m=>m.month.startsWith(year.value));
       const sum=k=>months.reduce((a,r)=>a+r[k],0);
       detail.replaceChildren();
       const [a,c]=group.value.split("|");
       const other=current().months.filter(m=>m.asset===a&&m.currency!==c&&m.month.startsWith(year.value));
       el("strong",venue.value+" · "+a+" · "+c+" · "+year.value,detail);
       if(other.length)el("p","Single currency only. Excludes "+n(other.reduce((v,m)=>v+m.observed,0))+" listing-months in "+[...new Set(other.map(m=>m.currency))].join(", ")+". No currency conversion.",detail);
       const minCount=starts=>Math.min(...starts.map(k=>months.find(m=>m.month.endsWith("-"+k))?.eligible??0));
       const quarters=minCount(["01","04","07","10"]);
       const monthly=minCount(Array.from({length:12},(_,i)=>String(i+1).padStart(2,"0")));
       el("p","Smallest eligible universe at scheduled decisions · monthly "+monthly+" · quarterly "+quarters+". Missing months count as zero. Holdings and exits are checked only when you run.",detail);
       el("h3",n(sum("eligible"))+" of "+n(sum("observed"))+" observed listing-months eligible",detail);
       el("p","Exclusions · "+n(sum("cash"))+" cash flags · "+n(sum("identity"))+" missing or malformed identifiers · "+n(sum("multiple"))+" multiple lines · "+n(sum("calendar_errors"))+" calendar errors",detail);
       el("p","Scheduled fills · "+n(sum("priced"))+" priced · "+n(sum("missing"))+" missing · "+n(sum("invalid"))+" invalid · "+n(sum("duplicates"))+" duplicate. Longer backtests require separate checks.",detail);
       if(months.every(m=>m.complete!==undefined)){
        el("h3",n(sum("complete"))+" complete monthly paths",detail);
        el("p","First failure · "+n(sum("entry"))+" entry · "+n(sum("holding"))+" holding · "+n(sum("boundary"))+" next rebalance or final mark · "+n(sum("ended"))+" history ended. Each path runs through the next monthly rebalance or the final 2020 session. These checks do not filter rankings.",detail);
       }
       if(sum("flat"))el("p",n(sum("flat"))+" eligible observations with zero 63-session volatility. Risk weighting requires positive variance.",detail);
       const absent=Array.from({length:12},(_,i)=>String(i+1).padStart(2,"0")).filter(k=>!months.some(m=>m.month.endsWith("-"+k)));
       if(absent.length)el("p","No signal rows for months "+absent.join(", ")+". These months do not count toward observed coverage.",detail);
       const box=el("details","",detail);
       el("summary",months.length+" of 12 months observed",box);
       for(const m of months)el("p",m.month+" · "+n(m.eligible)+" eligible · "+n(m.priced)+" priced",box);
       use.disabled=!sum("eligible");
       use.textContent="Use this universe · "+venue.value+" "+c+" "+year.value;
      }
      function years(){
       const previous=year.value;
       year.replaceChildren(...Array.from(new Set(rows().map(m=>m.month.slice(0,4)))).reverse().map(y=>new Option(y,y)));
       if([...year.options].some(o=>o.value===previous))year.value=previous;
       render();
      }
      function groups(){
       group.replaceChildren(...current().scopes.map(([a,c,num,pass])=>new Option(a+" · "+c+" · "+n(pass)+" / "+n(num),a+"|"+c)));
       if(venue.value===market.value&&[...group.options].some(o=>o.value===scope.value))group.value=scope.value;
       years();
      }
      if(data.markets.some(m=>m.market===market.value))venue.value=market.value;
      venue.onchange=groups;group.onchange=years;year.onchange=render;groups();
      use.onclick=()=>{
       clear();tier.value="gold";market.value=venue.value;scopeOptions(group.value);
       fields.unique.checked=true;fields.flexible.checked=fields.members.checked=fields.estimate.checked=false;restrictions();
       fields.symbols.value="";weights.value="";resetFilters();
       if(fields.rule.value==="custom")fields.rule.value=fields.control.value==="momentum_63"?"volatility_63":"momentum_63";
       showWeights();start.value=end.value=year.value;
       status.textContent=market.value+" · "+scope.value.replace("|"," · ")+" · "+year.value+" · single ISIN line · "+fields.bp.value+" bp per side. Basket, weighting and optional filters reset. Review both rules before running.";
       market.focus();
      };
     }catch(e){note.textContent=e.message;}
     finally{scan.disabled=false;}
    };
   }
   if(catalog.workspace){
    persistent=true;
    const link=el("a","Open coverage & quality dashboard");
    link.href="/data-quality";link.target="_blank";link.rel="noopener";
    root.insertBefore(link,status);
    library.querySelector("p").textContent="Recipes save automatically on this laptop. Restore a recipe to verify its result before comparison. Export JSON for a portable copy.";
    const builder=el("details","");root.insertBefore(builder,form);
    el("summary","Build and reuse a portfolio",builder);
    el("p","Set the market, ticker basket, strategy, control and costs below. Save the setup before or after testing. Saved settings do not establish eligibility.",builder);
    const titleInput=el("input","",el("label","Configuration name",builder));
    titleInput.maxLength=60;
    const savePlan=el("button","Save current setup",builder);
    const pick=el("select","",el("label","Saved portfolio setups",builder));
    const note=el("p","",builder);note.setAttribute("role","status");
    function templates(rows){
     pick.replaceChildren(new Option("Choose a setup…",""));
     rows.forEach(({name},i)=>pick.add(new Option(name,i)));
     pick.onchange=()=>{
      if(!pick.value)return;
      const item=rows[+pick.value];clear();
      if(item.plan.tier==="silver"&&(tierLabel.hidden||(item.plan.international?!world[item.plan.market]:!silverMarkets.has(item.plan.market)))){
       note.textContent="Restore the Silver evidence to open this setup.";pick.value="";return;
      }
      loadPlan(item.plan);
      titleInput.value=item.name;pick.value="";note.textContent="Loaded "+item.name+". Check coverage before running.";
     };
    }
    savePlan.onclick=async()=>{
     if(!form.reportValidity())return;
     const name=titleInput.value.trim();
     try{
      const reply=await request({action:"gold_template",name,snapshot,plan:plan()});
      templates(reply.templates);note.textContent="Saved setup · "+name;
     }catch(e){note.textContent=e.message;}
    };
    try{const reply=await request({action:"gold_saved",snapshot});savedList(reply.items);templates(reply.templates);}
    catch(e){saveStatus.textContent="Cannot load saved recipes. "+e.message;}
   }
   if(catalog.expandedAvailable){
    const panel=el("details","");
    root.insertBefore(panel,form);
    el("summary","Issuer evidence · expanded signals",panel);
    el("p","Retrospective · three equal positions · 63 sessions · 5 bp per side. The expanded run adds issuer-supported history and holding marks. Both require strict trades. Local currency, no liquidation. Issuer coverage can bias results.",panel);
    const body=el("div","",panel);
    panel.ontoggle=async()=>{
     if(!panel.open||body.textContent)return;
     body.textContent="Loading paired trials…";
     try{
      const {signals,trials}=await request({action:"gold_expanded"});
      body.replaceChildren();
      const recovered=r=>r.legs[0].reason&&!r.legs[1].reason;
      const lost=r=>!r.legs[0].reason&&r.legs[1].reason;
      el("p",Object.values(signals).reduce((a,b)=>a+b,0)+" added listing-months · "+trials.length+" pairs · "+trials.filter(recovered).length+" newly complete · "+trials.filter(lost).length+" newly blocked",body);
      const label=el("label","Issuer trial ",body);
      const pick=el("select","",label);
      pick.style.maxWidth="100%";
      const score=r=>recovered(r)?0:lost(r)?1:r.changed.length?2:3;
      trials.sort((a,b)=>score(a)-score(b));
      for(const r of trials){
       const flag=recovered(r)?"Recovered":lost(r)?"New block":r.legs[1].reason?"Blocked":"Complete";
       el("option",[flag,r.market,r.year,r.asset,r.currency,r.frequency,r.rule].join(" · "),pick);
      }
      const result=el("div","",body);
      pick.onchange=()=>{
       const r=trials[pick.selectedIndex];
       result.replaceChildren();
       el("p","Changed target dates · "+(r.changed.join(", ")||"None"),result);
       const pct=x=>(100*x).toFixed(2)+"%";
       goldReplay(r,5).forEach((a,i)=>{
        const text=a.reason?"Blocked · "+a.reason:"Net return "+pct(a.nav-1)+" · Maximum drawdown "+pct(a.drawdown)+" · "+(r.legs[i].used_marks||[]).length+" supplemental marks";
        el("p",(i?"Expanded":"Strict")+" · "+text,result);
       });
      };
      pick.onchange();
     }catch(error){body.textContent=error.message;}
    };
   }
   if(catalog.calendarTrials){
    const panel=el("details","");
    root.insertBefore(panel,form);
    el("summary","Calendar trials · Bangkok, Manila and Bucharest",panel);
    el("p","Experimental annual runs through 2020. Three equal positions, ranked before the first trade. Calendar marks can value holdings only. End values use the final mark without liquidation. No FX or taxes.",panel);
    const rows=catalog.calendarTrials;
    const completed=rows.filter(r=>r.status==="complete");
    el("p",completed.length+" of "+rows.length+" runs completed · "+completed.filter(r=>r.original!=="complete").length+" newly completed versus the original calendar.",panel);
    const venueNames={PSE:"Manila",BK:"Bangkok",RO:"Bucharest"};
    function pick(title,options){
     const label=el("label",title+" ",panel);
     const input=el("select","",label);
     for(const [key,value] of Object.entries(options))el("option",value,input).value=key;
     return input;
    }
    const venue=pick("Trial market",venueNames);
    const year=pick("Trial year",Object.fromEntries(Array.from({length:10},(_,i)=>[2011+i,2011+i])));
    year.value="2020";
    const kind=pick("Trial asset",{"Common Stock":"Common Stock",ETF:"ETF"});
    const freq=pick("Trial frequency",{monthly:"Monthly",quarterly:"Quarterly"});
    const label=el("label","Trial cost per side (bp) ",panel);
    const cost=el("input","",label);
    Object.assign(cost,{type:"number",min:"0",max:"100",step:"0.1",value:"5"});
    const result=el("div","",panel);
    result.setAttribute("aria-live","polite");
    function renderTrials(){
     result.replaceChildren();
     if(!cost.value||!cost.checkValidity()){el("p","Choose a cost between 0 and 100 bp.",result);return;}
     for(const r of rows.filter(r=>r.market===venue.value&&r.year===Number(year.value)&&r.asset===kind.value&&r.frequency===freq.value)){
      el("strong",names[r.rule],result);
      if(r.status!=="complete"){el("p","Blocked · "+r.reason,result);continue;}
      const net=goldReplay(r,cost.valueAsNumber)[0];
      const gross=goldReplay(r,0)[0];
      const pct=v=>(100*v).toFixed(2)+"%";
      el("p",(r.original==="complete"?"Completed":"Recovered")+" · "+r.days.length+" sessions · Net return "+pct(net.nav-1)+" · Maximum drawdown "+pct(net.drawdown)+" · "+r.calendar_marks+" calendar marks",result);
      el("p","Gross return "+pct(gross.nav-1)+" · Fees per 10,000 "+r.currency+" "+(net.fees*10000).toFixed(2)+" · "+r.holding_checks+" daily position returns checked",result);
      const orders=el("details","",result);
      el("summary","Signal and trade dates",orders);
      for(const [day,order] of Object.entries(r.legs[0].orders))
       el("p",order.signal+" → "+day+" · "+Object.values(order.ids).join(", "),orders);
     }
    }
    panel.addEventListener("input",renderTrials);
    renderTrials();
   }
   if(catalog.pse){
    const panel=el("details","");
    root.insertBefore(panel,form);
    el("summary","Calendar replay · Philippines 2020",panel);
    el("p","Exploratory replay of three equally weighted stocks selected monthly by 63-session momentum. Four exchange closures removed. No matched benchmark completed. This replay is separate from Gold presets.",panel);
    const label=el("label","Cost per side (basis points) ",panel);
    const cost=el("input","",label);
    Object.assign(cost,{type:"number",min:"0",max:"100",step:"0.1",value:"5"});
    const result=el("p","",panel);
    result.setAttribute("aria-live","polite");
    const packet=catalog.pse;
    const gross=goldReplay(packet,0)[0];
    const fmt=v=>(100*v).toFixed(2)+"%";
    cost.oninput=()=>{
     if(!cost.value||!cost.checkValidity()){result.textContent="Enter a cost from 0 to 100 bp.";return;}
     const net=goldReplay(packet,cost.valueAsNumber)[0];
     result.textContent=[packet.days.length+" trading days","Gross return "+fmt(gross.nav-1),
      "Net return "+fmt(net.nav-1),"Maximum drawdown "+fmt(net.drawdown),"Trading fees PHP "+(10000*net.fees).toFixed(2),
      "End value per PHP 10,000 · "+(net.nav*10000).toFixed(2)].join(" · ");
    };
    cost.oninput();
    const history=el("details","",panel);
    el("summary","Rebalance dates and holdings",history);
    for(const [day,order] of Object.entries(packet.legs[0].orders))
     el("p",day+" · "+Object.values(order.ids).join(", "),history);
   }
   if(reviewed){
    const note=el("p","Reviewed cash mode · Issuer-supported distributions apply to held positions. Gross cash is reinvested on the ex-date. Entries still require strict traded closes.",form);
    if(catalog.combined)note.textContent+=" Documented exchange holiday returns apply only to existing holdings. Rankings and fills are unchanged.";
    form.prepend(note);
   }
   if(presets?.length){
    const label=el("label","Previously complete comparisons · three positions and 5 bp per side",form);
    form.prepend(label);
    const find=el("label","Search completed presets by market, year or rule",form);
    form.prepend(find);
    const query=el("input","",find);query.type="search";
    const hits=el("span","",find);hits.setAttribute("aria-live","polite");
    const choose=el("select","",label);
    choose.add(new Option("Choose a matched year and schedule…",""));
    for(const [i,[m,a,c,y,f,rules,span=1]] of presets.entries()){
     choose.add(new Option([m,a,c,span===1?y:y+"–"+(+y+span-1),f,rules.map(r=>names[r].split(" · ")[0]).join(" / ")].join(" · "),i));
    }
    const all=Array.from(choose.options);
    query.onkeydown=e=>{if(e.key==="Enter")e.preventDefault();};
    query.oninput=()=>{
     const terms=query.value.toLowerCase().trim().split(/\s+/);
     choose.replaceChildren(...all.filter((o,i)=>!i||terms.every(t=>o.text.toLowerCase().includes(t))));
     choose.value="";
     hits.textContent=(choose.length-1)+" matched presets · Historical completions only. Changing settings can block a run.";
    };
    query.oninput();
    const guide=el("div","");
    root.insertBefore(guide,status);
    el("strong","Start a comparison",guide);
    if(markets.US?.some(c=>c[0]==="Common Stock"&&c[1]==="USD")){
     const members=el("button","Load dated US stock universe",guide);
     members.type="button";
     members.onclick=()=>{
      clear();loadPlan({market:"US",asset:"Common Stock",currency:"USD",start:2011,end:2020,frequency:"quarterly",rule:"momentum_63",control:"equal",count:10,bp:5,symbols:"",members:true,unique:false,estimate:false});
      status.textContent="Includes historical members and delisted listings. Missing trades or unresolved exits block results.";
     };
    }
    if(catalog.periods){
     const pick=el("select","",el("label","Fixed baskets by period",guide));
     pick.add(new Option("Choose a completed fixed basket…",""));
     const held=el("details","",guide);
     el("summary",catalog.periods.filter(x=>x.reason).length+" blocked fixed baskets and rule combinations",held);
     el("p","Retrospective selection. Many baskets overlap and reuse four stocks. These are examples, not independent tests. Each preset requires every ticker at every quarterly selection.",guide);
     catalog.periods.forEach(({plan:p,reason},i)=>{
      const label=[p.start+"–"+p.end,p.symbols,ruleName(p),"top "+p.count].join(" · ");
      if(reason)el("p",label+" · "+reason,held);
      else pick.add(new Option(label,i));
     });
     pick.onchange=()=>{
      if(!pick.value)return;
      clear();loadPlan(catalog.periods[+pick.value].plan);pick.value="";
      status.textContent="Fixed basket loaded. Editing settings can change coverage.";
     };
    }
    if(catalog.longScreen){
     const pick=el("select","",el("label","Five- and ten-year equity studies",guide));
     pick.add(new Option("Select a retrospective equity study…",""));
     const held=el("details","",guide);
     el("summary",catalog.longScreen.filter(x=>x.reason).length+" blocked long studies",held);
     catalog.longScreen.forEach(({plan:p,reason,minimum,maximum},i)=>{
      const text=[p.start+"–"+p.end,p.symbols,ruleName(p)].join(" · ");
      if(reason)el("p",text+" · "+reason,held);
      else pick.add(new Option(text+" · "+minimum+"–"+maximum+" eligible",i));
     });
     pick.onchange=()=>{
      if(!pick.value)return;
      clear();loadPlan(catalog.longScreen[+pick.value].plan);pick.value="";
      status.textContent="Retrospective basket selected with hindsight. Check dated signals before interpreting results.";
     };
    }
    if(catalog.equity){
     const equity=el("select","",el("label","Equity basket screen · varying eligibility",guide));
     equity.add(new Option("Choose a completed equity comparison…",""));
     const blocked=el("details","",guide);
     el("summary",catalog.equity.filter(x=>x.reason).length+" blocked equity screens",blocked);
     catalog.equity.forEach(({plan:p,reason,minimum,maximum},i)=>{
      const label=[tierName(p),p.market,p.symbols,p.start+"–"+p.end,p.frequency,ruleName(p)].join(" · ");
      if(reason)el("p",label+" · "+reason,blocked);
      else equity.add(new Option(label+" · "+minimum+"–"+maximum+" eligible",i));
     });
     equity.onchange=()=>{
      if(!equity.value)return;
      clear();loadPlan(catalog.equity[+equity.value].plan);equity.value="";
      status.textContent="Changing basket. Only two to four tickers qualified at each decision. Inspect dated coverage.";
     };
    }
    if(catalog.fiveYear){
     const examples=el("select","",el("label","Five-year ETF basket examples",guide));
     examples.add(new Option("Choose a five-year comparison…",""));
     const failures=el("details","",guide);
     const blocked=catalog.fiveYear.filter(x=>x.reason);
     el("summary",blocked.length+" blocked basket attempts",failures);
     catalog.fiveYear.forEach(({plan:p,reason,minimum,maximum},i)=>{
      const desc=[p.symbols,p.start+"–"+p.end,p.frequency,ruleName(p),"vs equal weight"].join(" · ");
      if(reason)el("p",desc+" · "+reason,failures);
      else examples.add(new Option(desc+" · "+minimum+"–"+maximum+" eligible",i));
     });
     const complete=catalog.fiveYear.filter(x=>!x.reason);
     const baskets=new Set(complete.map(x=>[x.plan.market,x.plan.symbols].join("|")));
     el("p","Separate basket screen · "+complete.length+" complete comparisons across "+baskets.size+" distinct baskets. The broad five-year scan has no matched pair.",guide);
     examples.onchange=()=>{
      if(!examples.value)return;
      clear();loadPlan(catalog.fiveYear[+examples.value].plan);examples.value="";
      status.textContent="Five-year settings loaded. Check signals or run the comparison.";
     };
    }
    el("p","Pick a completed example or set a market and basket. Check which listings qualify before running. Examples are selected for data availability and can introduce selection bias.",guide);
    el("button","1 · Choose a dataset",guide).onclick=()=>query.focus();
    el("button","2 · Inspect signals",guide).onclick=()=>{inspect.click();status.scrollIntoView();};
    el("button","3 · Run and compare",guide).onclick=()=>{run.click();status.scrollIntoView();};
    el("button","4 · Compare saved runs",guide).onclick=()=>{library.open=true;search.focus();};
    choose.onchange=()=>{
     if(!choose.value)return;
     clear();
     const [m,a,c,y,f,rules,span=1]=presets[+choose.value];
     tier.value="gold";market.value=m;scopeOptions(a+"|"+c);
     start.value=y;end.value=+y+span-1;fields.frequency.value=f;
     resetFilters();fields.rule.value=rules[0];fields.control.value=rules.at(-1);weights.value="";showWeights();showBenchmark();
     fields.bp.value=5;fields.count.value=3;fields.symbols.value="";
     fields.flexible.checked=fields.members.checked=fields.unique.checked=fields.estimate.checked=false;restrictions();
     choose.value="";
     status.textContent=reviewed?"Loaded reviewed cash settings. Run to recalculate.":"Loaded strict settings. Run to recalculate on the current package.";
    };
   }
   options(market,Object.fromEntries(Object.keys(markets).map(k=>[k,k])),"US");
   scopeOptions("ETF|USD");form.hidden=false;status.textContent=Object.keys(markets).length+" markets with qualifying signals.";
  }catch(e){status.textContent=e.message;}
 };
 if(location.hash==="#goldPanel")root.open=true;
 function clear(){version++;output.replaceChildren();status.textContent="";run.disabled=false;}
 form.oninput=clear;
 function plan(){
  const [asset,currency]=scope.value.split("|");
  const p={asset,currency};
  if(tier.value==="silver"||tier.value==="dividends"){
   p.tier="silver";
   if(tier.value==="dividends"||market.value!=="SA"&&world[market.value])p.international=true;
  }
  for(const [k,node] of Object.entries(fields))if(k!=="scope")
   if(!["weights","cap"].includes(k)||fields.rule.value==="custom")p[k]=node.type==="number"?node.valueAsNumber:node.type==="checkbox"?node.checked:node.value;
  if(!p.flexible)delete p.flexible;
  if(p.control!=="passive")delete p.benchmark_symbols;
  if(p.weighting==="equal")delete p.weighting;
  for(const key of ["min_adv","max_vol_pct"])if(fields[key].value===""||p[key]===0)delete p[key];
  return p;
 }
 function display(p,packet,accounts,receipt){
  const blocked=accounts.some(a=>a.reason);
  if(p.flexible){
   el("strong","Flexible sizing · up to "+p.count+" positions per rule",output);
   if(!blocked){
    const sizes=Object.values(packet.legs[0].orders).map(o=>Object.keys(o.ids).length);
    el("p",Math.min(...sizes)+"–"+Math.max(...sizes)+" positions held. Below the cap at "+sizes.filter(n=>n<p.count).length+" of "+sizes.length+" rebalances.",output);
    if(Object.entries(packet.legs[0].orders).every(([d,o])=>JSON.stringify(o.ids)===JSON.stringify(packet.legs[1].orders[d].ids)))
     el("strong","Both rules selected identical holdings at every rebalance.",output);
   }
  }
  const labels=[ruleName(p),names[p.control]+(p.benchmark_symbols?" · "+p.benchmark_symbols:"")];
  const size=new Set(p.symbols.toUpperCase().split(/[,\s]+/).filter(Boolean)).size;
  if(size&&packet.legs.slice(0,p.benchmark_symbols?1:2).some(l=>Object.values(l.orders||{}).some(o=>o.eligible<size)))
   el("strong","Some requested tickers lacked signals. This run used a changing subset. Check signal coverage for dates.",output);
  const fmt=x=>(x*100).toFixed(2)+"%";
  function table(parent,headers){
   const box=el("div","",parent);box.className="scroll";
   const t=el("table","",box),h=t.createTHead().insertRow(),b=t.createTBody();
   for(const header of headers)el("th",header,h);
   return values=>{const tr=b.insertRow();for(const value of values)tr.insertCell().textContent=value;};
  }
  el("p",p.market+" · "+p.asset+" · "+packet.days[0]+" – "+packet.days.at(-1)+" · "+p.bp+" bp · "+(p.estimate?"Estimated cash scenario":"Strict exits"),output);
  if(limits(p))el("p","Both portfolios · "+limits(p),output);
  if(p.tier==="silver"){
   const box=el("article","",output);
   box.id="silverEvidence";
   el("strong","Silver · exploratory comparison",box);
   const added=!blocked&&packet.strictReasons.some(Boolean);
   el("p",blocked?"Silver remains blocked.":added?"Silver completed a comparison blocked under Gold.":"Gold also completed. Both accounts are unchanged.",box);
   const exchange=p.market==="SA"&&!p.international;
   const line=table(box,["Portfolio","Gold control","Silver",exchange?"B3 marks":"Payments"]);
   packet.legs.forEach((leg,i)=>line([i?"Benchmark":"Strategy",packet.strictReasons[i]||"Complete",
       accounts[i].reason||"Complete",leg.distributions.length]));
   const sources=packet.legs.flatMap(l=>l.distributions);
   if(sources.length&&!exchange){
    const issuers=sources.filter(e=>e.source==="issuer").length;
    el("p","Payments across both portfolios · "+issuers+" issuer-supported · "+(sources.length-issuers)+" archive-only",box);
   }
   const evidence=el("details","",box);
   el("summary",(exchange?"Exchange":"Dividend")+" evidence · "+packet.silverRelease.slice(0,12),evidence);
   if(exchange){
    const row=table(evidence,["Portfolio","Listing","Session","Return","Source"]);
    packet.legs.forEach((leg,i)=>leg.distributions.forEach(e=>row([i?"Benchmark":"Strategy",
        e.code+" · "+e.id,e.day,fmt(e.economic_return),e.source])));
   }else{
   el("p","Gross distributions enter the holding return on the ex-date. Archive evidence lacks independent issuer confirmation. Neither source changes the Gold grade.",evidence);
   const row=table(evidence,["Portfolio","Listing","Ex-date","Gross amount","Evidence","Receipt"]);
   packet.legs.forEach((leg,i)=>leg.distributions.forEach(e=>row([i?"Benchmark":"Strategy",
       e.code+" · "+e.id,e.day,e.amount+" "+p.currency,e.source,e.receipt])));
   }
   const strict=el("button","Run matching Gold control",box);
   strict.onclick=()=>{const {tier:ignored,international:unused,...control}=p;loadPlan(control);launch(control);};
  }
  const periods=el("button","Compare historical periods",output);
  periods.type="button";
  periods.onclick=async()=>{
   periods.disabled=true;
   const id=version;
   el("p","Each window starts fresh with identical settings and its own opening costs. The decade overlaps both five-year periods. These trials are not saved.",output);
   const add=table(output,["Years","Strategy CAGR","Control CAGR","Growth gap","Drawdown","Control drawdown","Status"]);
   const identities=new Map();
   for(const [start,end] of [[2011,2015],[2016,2020],[2011,2020]]){
    const span=start+"–"+end;
    try{
     const trial=start===p.start&&end===p.end?packet:await request({action:"gold_replay",plan:{...p,start,end},snapshot});
     if(id!==version)return;
     if(trial.snapshot!==snapshot)throw Error("Snapshot changed");
     const reasons=trial.legs.map(l=>l.reason).filter(Boolean);
     if(reasons.length)throw Error(reasons.join(" / "));
     const expected=(end-start+1)*(p.frequency==="quarterly"?4:12);
     if(trial.legs.some(l=>Object.keys(l.orders||{}).length!==expected))
      throw Error("Incomplete rebalance history");
     if(size&&trial.legs.some(l=>Object.values(l.orders).some(o=>o.eligible!==size)))
      throw Error("Incomplete fixed basket");
     if(size){
      const current=new Map(identities);
      for(const leg of trial.legs)for(const order of Object.values(leg.orders))
       for(const [key,symbol] of Object.entries(order.ids)){
        if(current.has(symbol)&&current.get(symbol)!==key)throw Error("Listing identity changed for "+symbol);
        current.set(symbol,key);
       }
      for(const [symbol,key] of current)identities.set(symbol,key);
     }
     const [a,b]=goldReplay(trial,p.bp);
     if(a.reason||b.reason)throw Error([a.reason,b.reason].filter(Boolean).join(" / "));
     add([span,fmt(a.cagr),fmt(b.cagr),((a.cagr-b.cagr)*100).toFixed(2)+" pp",fmt(-a.drawdown),fmt(-b.drawdown),"Complete"]);
    }catch(e){if(id!==version)return;add([span,"—","—","—","—","—",e.message]);}
   }
   periods.textContent="Period comparison complete";
  };
  if(reviewed&&!blocked){
   const events=packet.legs.flatMap((leg,i)=>leg.distributions.map(e=>[labels[i],e]));
   el("p",events.some(([,e])=>e.kind==="calendar")?"Documented holiday returns used":events.length?"Reviewed cash used · gross reinvestment on the ex-date":"No supplemental cash returns used.",output);
   for(const [name,e] of events){
    const line=el("p",(e.kind==="calendar"?[name,e.code,e.day,fmt(e.economic_return)]:[name,e.code,e.isin,e.day,e.amount+" "+e.currency]).join(" · "),output);
    e.sources.forEach((href,i)=>{
     const link=el("a"," Source "+(i+1),line);
     link.href=href;link.target="_blank";link.rel="noopener noreferrer";
    });
   }
  }
  if(p.estimate&&!packet.legs.some(leg=>leg.events.length))
   el("p","No estimated cash proceeds applied before completion or the first blocker.",output);
  if(blocked){
   el("strong","Comparison blocked. No partial performance reported.",output);
   accounts.forEach((a,i)=>el("p",labels[i]+" · "+(a.reason||"Complete"),output));
   el("p","Check the dated price or exit evidence first. To test the interface, load a previously complete preset. Keep the original failed attempt separate.",output);
  }else{
   const headline=el("div","",output);
   el("strong",p.frequency+" · "+(p.symbols||"All eligible listings")+" · "+p.bp+" bp per side",headline);
   el("p","Strategy minus control · "+((accounts[0].cagr-accounts[1].cagr)*100).toFixed(2)+" percentage points of annual growth · "+((accounts[0].drawdown-accounts[1].drawdown)*100).toFixed(2)+" points of drawdown depth",headline);
   metrics(headline,accounts,["Strategy","Control"]);
   const edit=el("button","Adjust strategy",headline);
   edit.onclick=()=>fields.rule.focus();
   const row=table(output,["Rule","Net CAGR","Drawdown","Volatility","Turnover","Fees","End per 10,000 "+p.currency]);
   accounts.forEach((a,i)=>row([labels[i],fmt(a.cagr),fmt(-a.drawdown),fmt(a.volatility),fmt(a.turnover),(10000*a.fees).toFixed(2),(10000*a.nav).toFixed(2)]));
   el("p","End value difference · "+(10000*(accounts[0].nav-accounts[1].nav)).toFixed(2)+" "+p.currency+". Fractional positions, no FX conversion. Final holdings marked at close.",output);
   if(/^(momentum|reversal)_/.test(p.rule)){
    const test=el("button","Compare 63, 126 and 252 sessions",output);
    test.type="button";
    test.onclick=async()=>{
     test.disabled=true;
     const id=version;
     el("p","Exploratory sensitivity only. The control and eligibility rules stay fixed. Variants are not saved.",output);
     const add=table(output,["Sessions","Cost (bp)","CAGR","Control CAGR","Drawdown","Worst 252 sessions","Status"]);
     for(const n of [63,126,252]){
      const rule=p.rule.split("_")[0]+"_"+n;
      const held=reason=>add([n,"—","—","—","—","—",reason]);
      if(rule===p.control){held("Same as control");continue;}
      try{
       const trial=rule===p.rule?packet:await request({action:"gold_replay",plan:{...p,rule},snapshot});
       if(id!==version)return;
       if(trial.snapshot!==snapshot)throw Error("Snapshot changed");
       for(const bp of [...new Set([0,p.bp,20])].sort((a,b)=>a-b)){
        const [a,b]=goldReplay(trial,bp);
        if(a.reason||b.reason){add([n,bp,"—","—","—","—",[a.reason,b.reason].filter(Boolean).join(" / ")]);continue;}
        const {worst}=goldRiskStats(a.path);
        add([n,bp,fmt(a.cagr),fmt(b.cagr),fmt(-a.drawdown),worst==null?"Too short":fmt(worst),"Complete"]);
       }
      }catch(e){if(id!==version)return;held(e.message);}
     }
     test.textContent="Sensitivity complete";
    };
   }
   const sensitivity=el("details","",output);
   el("summary","Trading cost sensitivity · unchanged signals",sensitivity);
   const feesRow=table(sensitivity,["bp per side","Strategy CAGR","Control CAGR","Growth gap"]);
   for(const fee of [...new Set([0,5,20,p.bp])].sort((a,b)=>a-b)){
    const [a,b]=fee===p.bp?accounts:goldReplay(packet,fee);
    if(a.reason||b.reason)feesRow([fee,"Blocked","Blocked","—"]);
    else feesRow([fee,fmt(a.cagr),fmt(b.cagr),((a.cagr-b.cagr)*100).toFixed(2)+" pp"]);
   }
   experiments.set(receipt.check,{...receipt,days:packet.days,risk:goldRiskStats(accounts[0].path)});refresh();
   if(persistent)void remember(receipt);
   const download=el("button",p.tier?"Save Silver result JSON":"Save Gold result JSON",output);download.type="button";
   download.onclick=()=>downloadFundReport({check:receipt.check,report:receipt.report});
  }
  packet.legs.forEach((leg,i)=>{
   for(const e of leg.events)el("p",labels[i]+" · "+e.day+" · "+e.code+" · assumed cash "+e.cash+" per share · "+e.source,output);
   if(!leg.orders)return;
   const box=el("details","",output);el("summary",labels[i]+" · signal and fill history",box);
   const row=table(box,["Signal","Fill","Eligible","Positions","Tickers"]);
   for(const [day,v] of Object.entries(leg.orders)){
    const holdings=Object.entries(v.ids).map(([key,symbol])=>v.weights?symbol+" "+fmt(v.weights[key]):symbol);
    row([v.signal,day,v.eligible,holdings.length,holdings.join(", ")]);
   }
  });
 }
 async function launch(p,expected){
  clear();const id=version,begin=performance.now();
  run.disabled=true;status.textContent="Checking "+tierName(p)+" signals, fills and exits…";
  try{
   const packet=await request({action:"gold_replay",plan:p,snapshot});
   if(id!==version)return;
   if(packet.snapshot!==snapshot)throw Error("Snapshot changed.");
   const accounts=goldReplay(packet,p.bp);
   const report={type:"gold",version:1,snapshot,plan:p,accounts,inputs:await signalMemoCheck(packet)};
   if(p.tier==="silver"){
    report.type="silver";
    if(!packet.silverRelease||!packet.strictReasons)throw Error("Silver evidence unavailable.");
    report.silver={release:packet.silverRelease,strictReasons:packet.strictReasons,
       distributions:packet.legs.map(l=>l.distributions)};
   }
   if(reviewed)report.reviewedCash=packet.legs.map(leg=>leg.distributions);
   const check=await signalMemoCheck(report);
   if(id!==version)return;
   if(expected&&expected!==check)throw Error("Backtest replay differs. Results withheld.");
   if(expected)loadPlan(p);
   display(p,packet,accounts,{report,check});
   status.textContent=(expected?tierName(p)+" replay matched · ":"")+packet.days.length+" sessions · "+Math.round(performance.now()-begin)+" ms · "+check.slice(0,12);
  }catch(e){if(id===version){output.replaceChildren();status.textContent=e.message;}}
  finally{if(id===version)run.disabled=false;}
 }
 form.onsubmit=e=>{e.preventDefault();launch(plan());};
 file.onchange=async()=>{
  const input=file.files[0];file.value="";if(!input)return;
  clear();const id=version;
  try{
   if(input.size>6*1024*1024)throw Error("Choose a Gold result up to 6 MiB.");
   const {report,check}=JSON.parse(await input.text());
   if(id!==version)return;
   if(report.type!==(report.plan.tier==="silver"?"silver":"gold")||report.snapshot!==snapshot||await signalMemoCheck(report)!==check)
    throw Error("Changed report or different Gold snapshot.");
   if(id===version)await launch(report.plan,check);
  }catch(e){if(id===version)status.textContent=e.message;}
 };
};
