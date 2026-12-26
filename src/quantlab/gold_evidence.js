if(data.tradeReview){
 const section=by("tradeChecks");
 const cases=data.tradeReview;
 add(section,"h3","Follow-up evidence · "+cases.length+" previously unresolved");
 add(section,"p","The original checks above stay frozen. An exact dated amount does not establish historical identity, cash settlement or an executable price. Overlap checks top-ten quarterly targets and previous holdings, regardless of earlier blockers.");
 const status=add(section,"select","");
 status.id="followStatus";status.setAttribute("aria-label","Follow-up status");
 for(const name of ["All","Ranked overlap",...new Set(cases.map(x=>x.status))]){
  const n=cases.filter(x=>name==="All"||name===x.status||(name==="Ranked overlap"&&x.overlaps.length)).length;
  status.add(new Option(name+" · "+n,name));
 }
 const view=add(section,"div","");view.id="followRows";
 status.onchange=()=>{
  view.replaceChildren();
  for(const x of cases){
   if(status.value!=="All"&&status.value!==x.status&&!(status.value==="Ranked overlap"&&x.overlaps.length))continue;
   const row=add(view,"details","");
   add(row,"summary",x.day+" · "+x.symbol+" · "+x.status);
   add(row,"p","Listing "+x.listing+" · archive "+x.archived+" · reference "+x.amount+(x.other?" and "+x.other:""));
   add(row,"p",x.overlaps.join(", ")||"No ranked overlap");
   if(x.note)add(row,"p",x.note);
   for(const url of [x.url,x.second,x.issuer].filter(Boolean)){
    const a=add(row,"a",new URL(url).hostname+" ↗ ");a.href=url;a.rel="noopener noreferrer";a.target="_blank";
   }
  }
 };
 status.onchange();
}
if(data.windows){
 const box=add(by("builder"),"details","");box.id="coverageGaps";
 add(box,"summary","Fixed reference · strict coverage for 10 positions vs SPY");
 add(box,"p","All 820 quarter ranges per rule through 2020. These fixed tests ignore the form settings. Each isolated gap is the only missing mark in that many windows. A correction still requires qualification.");
 table(box,[["Rule","Ready","Blocked"],...data.windows.map(x=>[x.rule,x.ready,x.total-x.ready])]);
 const gaps=data.windows.flatMap(x=>x.isolated.map(([day,code,key,n])=>[code,day,x.rule,n])).sort((a,b)=>b[3]-a[3]);
 const totals=new Map();
 for(const x of data.windows)for(const [day,code,key,n] of x.isolated){
  const item=totals.get(key)||{code,dates:new Set(),n:0};
  item.dates.add(day);item.n+=n;totals.set(key,item);
 }
 add(box,"h3","Isolated gaps by listing");
 add(box,"p","Each rule and date range counts separately. A single dated mark can affect several rules.");
 table(box,[["Listing","Distinct dates","Windows"],...[...totals.values()].sort((a,b)=>b.n-a.n).map(x=>[x.code,x.dates.size,x.n])]);
 add(box,"h3","By date and rule");
 table(box,[["Listing","Date","Rule","Isolated windows"],...gaps]);
}
if(data.priceReview){
 const box=add(by("builder"),"details","");box.id="priceReview";
 const count=x=>Object.values(x.rules).reduce((a,b)=>a+b,0);
 const n=data.priceReview.reduce((sum,x)=>sum+count(x),0);
 add(box,"summary","Price reconciliation · "+n+" affected rule windows");
 add(box,"p","These marks remain excluded from strict runs. Each window has one gap. The same date range can count under different rules.");
 table(box,[["Listing","Session","Windows","Finding"],...data.priceReview.map(x=>[x.code,x.day,count(x),x.result])]);
 add(box,"p","Gross return includes cash in ending wealth. Back adjustment subtracts cash from the prior close. The gaps below compare each method with the ratio of archived adjusted closes.");
 for(const x of data.priceReview){
  const row=add(box,"details","");
  add(row,"summary",x.code+" · "+x.day+" · "+percent(x.gross_return));
  add(row,"p","Raw closes · "+x.prior_day+" "+usd(x.prior)+" → "+x.day+" "+usd(x.close));
  if(x.cash)add(row,"p","Cash per share · archive $"+x.cash+" · reference $"+x.reference_cash+" · "+x.cash_check);
  add(row,"p","Gross gap "+x.gross_gap_bp.toFixed(4)+" bp · back-adjusted gap "+x.back_gap_bp.toFixed(4)+" bp");
  add(row,"p",Object.entries(x.rules).map(([k,v])=>k+" × "+v).join(" · "));
  for(const url of x.urls){
   const link=add(row,"a",new URL(url).hostname+" ↗ ");link.href=url;link.target="_blank";link.rel="noopener noreferrer";
  }
 }
}
function showRuns(replay,id,heading,n,diagnostic=false){
 const {marks,cases}=replay;
 const box=add(by("builder"),"details","");
 box.id=id;box.classList.add("replayPanel");
 by("builder").insertBefore(box,by("form"));
 add(box,"summary",heading);
 if(id==="etfQualified")add(box,"p","80 SPY, 93 TNA, 33 RXL and 21 joint TNA + RXL windows. TNA closes match exactly. RXL agrees at cent precision. We keep the archived sub-cent values for continuity. Holding returns only. No trading or volume approval.");
 if(diagnostic)add(box,"p","Sensitivity only. These repeat 54 qualified windows with the independent cent quotes for RXL. They add no new windows.","hold");
 add(box,"p","Fixed research replay · 10 equal positions · quarterly · SPY buy and hold · 5 bp per side. Only the indicated holding dates change. Dates overlap, and only previously blocked windows are shown. Do not average these as independent trials.");
 const label=add(box,"p","Checking daily paths…");

 const ensure=ok=>{if(!ok)throw Error("Replay mismatch")};
 function verify(actual,expected){
  ensure(!actual.reason&&actual.path.length===expected.path.length);
  for(const k of ["nav","drawdown","fees","turnover"])ensure(Math.abs(actual[k]-expected[k])<1e-10);
  ensure(actual.path.every((v,i)=>Math.abs(v-expected.path[i])<1e-10));
 }
 try{
  const seen=new Set();
  const results=cases.map(({rule,first,last,day,dates=[day],strategy,control})=>{
   const identity=JSON.stringify([rule,first,last]);
   ensure(!seen.has(identity)&&dates[0]===day&&dates.every((d,i)=>!i||dates[i-1]<d));
   seen.add(identity);
   if(diagnostic)ensure(marks[day].code==="RXL");
   const m=marks[day],q=data.quarters[m.quarter];
   const p={rule,first,last,count:10,policy:"strict",bp:5};
   const benchmark=m.code==="SPY";
   ensure((diagnostic?["TNA","RXL"].includes(m.code):benchmark||["ECYT","TNA","RXL"].includes(m.code))&&m.offset>0&&m.offset<q.days.length-1&&q.days[m.offset]===day);
   const failed=continuousLeg(data,p,benchmark?"SPY":null);
   ensure(failed.reason?.startsWith(m.code+" · "+day+" · "));
   const quarters=data.quarters.slice();
   for(const date of dates){
   const m=marks[date],q=quarters[m.quarter],col=q.tape[m.key].slice();
   ensure((m.code===marks[day].code||(marks[day].code==="RXL"&&m.code==="TNA"))&&m.offset>0&&m.offset<q.days.length-1&&q.days[m.offset]===date);
   ensure(first<=m.quarter&&m.quarter<=last&&col[m.offset]===null&&Number.isFinite(m.value));
   col[m.offset]=m.value;
   quarters[m.quarter]={...q,tape:{...q.tape,[m.key]:col}};
   }
   const revised={...data,quarters};
   const a=continuousLeg(revised,p),b=continuousLeg(revised,p,"SPY");
   verify(a,strategy);verify(b,control);
   ensure(q.tape[m.key][m.offset]===null);
   return {rule,day,dates,code:[...new Set(dates.map(d=>marks[d].code))].join("+"),start:a.days[0],end:a.days.at(-1),a,b};
  });
  ensure(results.length===n);
  label.textContent=n+(diagnostic?" verified sensitivity calculations · ":" verified comparisons · ")+results.reduce((n,x)=>n+x.a.path.length,0).toLocaleString("en-US")+" paired daily values. The standard builder keeps its original strict data.";
  add(box,"button","Download all "+n+(diagnostic?" sensitivities":" comparisons")).onclick=()=>{
   const rows=[["rule","positions","start","end","sessions","bp_per_side","correction","session","holding_return","strategy_net","spy_net","gap_pp","strategy_drawdown","spy_drawdown","strategy_fees_per_10000","spy_fees_per_10000","strategy_annual_turnover","snapshot","batch"]];
   for(const x of results)rows.push([x.rule,10,x.start,x.end,x.a.path.length,5,x.code,x.dates.join(" | "),x.dates.map(d=>marks[d].value).join(" | "),
    x.a.nav-1,x.b.nav-1,100*(x.a.nav-x.b.nav),-x.a.drawdown,-x.b.drawdown,10000*x.a.fees,10000*x.b.fees,x.a.turnover,data.snapshot,data.batch]);
   if(etf)for(const [i,row] of rows.entries())row.push(i===0?"scope":diagnostic?"sensitivity_only":"qualified_holding");
   const link=document.createElement("a");
   link.href=URL.createObjectURL(new Blob([rows.map(r=>r.join(",")).join("\r\n")+"\r\n"],{type:"text/csv"}));
   link.download=etf?(diagnostic?"etf-sensitivities.csv":"etf-qualified.csv"):"holding-replays.csv";link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1000);
  };
  const filter=add(box,"select","");
  filter.setAttribute("aria-label","Holding correction");
  for(const day of ["All",...Object.keys(marks).sort()])filter.add(new Option(day==="All"?"All corrections":marks[day].code+" · "+day,day));
  const output=add(box,"div","");
  const render=()=>{
   output.replaceChildren();
   const selected=results.filter(x=>filter.value==="All"||x.dates.includes(filter.value));
   table(output,[["Mark","Ranking","First","Last","Strategy","SPY","Gap (pp)","Strategy drawdown","SPY drawdown"],
   ...selected.map(x=>[x.dates.map(d=>marks[d].code+" "+d).join(" / "),x.rule,x.start,x.end,percent(x.a.nav-1),percent(x.b.nav-1),
    ((x.a.nav-x.b.nav)*100).toFixed(2),percent(-x.a.drawdown),percent(-x.b.drawdown)])]);
  };
  filter.onchange=render;render();
 }catch{
  label.textContent="Verification failed. Corrected results withheld.";
  label.className="hold";
 }
}

if(data.qualified)showRuns(data.qualified,"qualifiedRuns","Qualified holding returns · 25 historical comparisons",25);
if(data.reviewedRuns){
 const replay=data.reviewedRuns;
 showRuns(replay,"etfQualified","227 qualified holding replays · SPY, TNA and RXL",227);
 showRuns(replay.sensitivity,"etfSensitivity","RXL price sensitivity · 54 overlapping windows",54,true);
}
