const etf=Boolean(data.universe);
const menu=by("universes");
for(const [id,label] of [["stocks","US stocks"],["etf","US ETFs"]]){
 const b=add(menu,"button",label,(id==="etf")===etf?"ok":"");
 b.disabled=(id==="etf")===etf;
 b.onclick=()=>{location.hash=id};
}
window.addEventListener("hashchange",()=>{if((location.hash==="#etf")!==etf)location.reload()});
if(etf){
 document.querySelector("header span").textContent="US ETFs · 2011–2020";
 by("intro").textContent="Rank US ETFs using the preceding close. The eligible list changes each month. The universe includes leveraged and inverse funds.";
 by("stockAssumptions").hidden=true;
 by("mode").replaceChildren(new Option("Strict prices","strict"));
 document.documentElement.classList.add("fundView");
}
const stats=by("funnel");
const done=data.windows.reduce((s,x)=>s+x.ready,0),total=data.windows.reduce((s,x)=>s+x.total,0);
const gapCount=data.windows.reduce((s,x)=>s+x.single.length,0);
add(stats,"p","Coverage uses a fixed reference portfolio of 10 positions against SPY. Changing your benchmark updates the comparison below.");
if(etf&&data.reviewedRuns){
 const extra=data.reviewedRuns.cases.length;
 add(stats,"p", (done+extra)+" of "+total+" fixed comparisons available · "+done+" strict + "+extra+" reviewed holding replays. The "+data.reviewedRuns.sensitivity.cases.length+" sensitivity runs repeat existing windows.");
}
const cards=add(stats,"div","","stats");
const kpis=etf?[["Distinct dated ETFs",data.stats.distinct],["5-year complete",data.stats.spans[1][2]]]:[["Reviewed events",data.review.total]];
for(const [title,v] of [...kpis,["Fixed SPY runs · strict",done+" / "+total],["Fixed SPY runs · one gap",gapCount]]){
 const cell=add(cards,"div","");add(cell,"small",title);add(cell,"strong",v);
}
const box=add(stats,"details","");
add(box,"summary","Data quality and coverage");
add(box,"p","Frozen US discovery through 2020-12-31 · snapshot "+data.snapshot.slice(0,12)+". Counts use ten quarterly positions against SPY over overlapping date ranges. No live delivery status.");
if(etf){
 add(box,"p","Complete histories require a clean signal every month and a strict return and positive price every session. Rankings never use these full-period counts.");
 table(box,[["Through 2020","Continuous signals","Complete histories"],...data.stats.spans.map(([y,s,n])=>[y+"–2020",s,n])]);
 const count=data.stats.months.reduce((n,x)=>n+x[4],0);
 add(box,"p",count.toLocaleString("en-US")+" eligible listing-months · "+(total-done).toLocaleString("en-US")+" blocked comparisons. Each window uses the universe at its own signal dates.");
 const month=add(box,"select","");month.setAttribute("aria-label","Signal month");
 data.stats.months.forEach(([day],i)=>month.add(new Option(day.slice(0,7),i)));
 month.value=String(data.stats.months.length-1);
 const stage=add(box,"div","");
 month.onchange=()=>{
  const [date,raw,cash,ids,pass]=data.stats.months[Number(month.value)];
  stage.replaceChildren();
  table(stage,[["First session","Signal rows","Cash flags","Identity holds","Eligible"],[date,raw,cash,ids,pass]]);
 };
 month.onchange();
}else{
 add(box,"p","Frozen event review across stock listing dates. Multiple categories are counted once.");
 table(box,[["Review","Events"],...Object.entries(data.review.counts)]);
}
if(etf&&data.reviewedRuns){
 const r=data.reviewedRuns.remaining;
 add(box,"h3","Remaining gaps after holding review");
 add(box,"p",r.blocked+" blocked comparisons · "+r.singles+" with one gap · "+r.pairs+" with two · "+(r.blocked-r.singles-r.pairs)+" with three or more. Each comparison is counted once. Both observations in a pair must clear review.");
 const filter=add(box,"select","");
 filter.id="gapSize";
 filter.setAttribute("aria-label","Remaining gaps per comparison");
 for(const [name,value] of [["One or two gaps","0"],["One gap","1"],["Two gaps","2"]])filter.add(new Option(name,value));
 const results=add(box,"div","");
 results.id="remainingRows";
 filter.onchange=()=>{
  results.replaceChildren();
  table(results,[["Missing observations","Windows","Review"],...r.rows
   .filter(row=>!Number(filter.value)||row.cells.length===Number(filter.value))
   .map(row=>[row.cells.map(([code,day])=>code+" · "+day).join(" + "),row.windows,row.interior?"Holding":"Boundary"])]);
 };
 filter.onchange();
}
add(box,"h3","Original strict gaps before holding review");
add(box,"p","Each listed event is the only missing observation in the indicated windows. Evidence categories are review leads. No automatic substitutions.");
table(box,[["Ticker","Day","Listing","Review","Windows"],...data.review.queue]);
if(etf){
 const events=data.review.evidence.filter(x=>x.cash!==undefined);
 if(!events.length)add(box,"p","Event extract unavailable. Gaps are unclassified.","hold");
 if(events.length){
  add(box,"h3","Distribution review");
  add(box,"p","The gap compares gross cash returns with adjusted-close returns in basis points. The fit column tests the back-adjustment formula at four-decimal precision. Neither check clears a price.");
  table(box,[["Listing","Day","Cash","Gap (bp)","Fit","Evidence"],...events.map(x=>[x.code,x.day,x.cash,x.gap_bp.toFixed(3),x.fits?"Yes":"Review",x.check||"Source needed"])]);
  for(const x of events.filter(x=>x.url)){
   const line=add(box,"p",x.code+" · "+x.day+" · "+x.label+" · ");
   const a=add(line,"a","Reference "+x.reference+" ↗");
   a.href=x.url;a.target="_blank";a.rel="noopener noreferrer";
  }
 }
}
