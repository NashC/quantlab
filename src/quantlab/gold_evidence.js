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
 add(box,"summary","Strict coverage · 10 positions vs SPY");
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
