"use strict";
globalThis.mountSignalBatch=function(root,context,open){
 root.innerHTML=`<details><summary>Parameter sweep and walk-forward tests</summary>
 <p>Keep the current signal, dates, universe, skip, buffer, schedule and pricing. Enter 2–12 combinations. Each window starts fresh and includes entry costs. All tests are exploratory and use retrospective membership.</p>
 <label>Lookbacks in sessions<input value="63,126,252" maxlength="80"></label>
 <label>Position counts<input value="5,10" maxlength="80"></label>
 <label>Optional dated holdings and leverage JSON<input type="file" id="localEvidence" accept=".json"></label>
 <small>Use snapshots for the exact signal close. Signed targets inform exclusion tests. The original strategy stays unchanged. Clear replay removes the file selection.</small>
 <button type="button">Test grid</button><p role="status"></p><div></div></details>`;
 const [looks,sizes,file]=root.querySelectorAll("input"),button=root.querySelector("button");
 const status=root.querySelector("[role=status]"),out=root.querySelector("div");
 let generation=0;
 function clear(){generation++;out.replaceChildren();status.textContent="";button.disabled=false;}
 looks.oninput=sizes.oninput=file.onchange=clear;
 function text(tag,value){const el=document.createElement(tag);el.textContent=value;out.append(el);}
 function table(headers,parent=out){
  const box=document.createElement("div"),t=document.createElement("table");
  box.className="scroll";box.append(t);parent.append(box);
  const head=t.createTHead().insertRow(),body=t.createTBody();
  for(const v of headers){const th=document.createElement("th");th.textContent=v;head.append(th);}
  return values=>{const row=body.insertRow();for(const v of values)row.insertCell().textContent=v;return row;};
 }
 const fmt=(x,unit="%")=>Number.isFinite(x)?(100*x).toFixed(2)+unit:"—";
 const label=s=>s.lookback+" / "+s.count;
 button.onclick=async()=>{
  clear();const id=generation,{pack,current:r}=context();
  if(!r){status.textContent="Recalculate the signal first.";return;}
  button.disabled=true;
  async function pause(){
   await new Promise(resolve=>setTimeout(resolve,0));
   if(id!==generation)throw Error("Cancelled");
  }
  try{
   const source=file.files[0];
   if(source?.size>8000000)throw Error("Use a snapshot file of at most 8 MB.");
   const evidence=source?signalEvidence(JSON.parse(await source.text())):new Map();
   if(id!==generation)return;
   const grid=signalGrid(r.settings,looks.value,sizes.value),m=pack.menus[r.menu],p=pack.panels[m.period],runs=[];
   for(const s of grid){
    status.textContent="Testing "+(runs.length+1)+" of "+grid.length;
    await pause();runs.push(signalTrial(p,m,s,r.valuation,r.bp,true));
   }
   status.textContent="Checking successive training windows…";
   const folds=await signalForward(p,m,grid,r.valuation,r.bp,pause,(fold,plan,ranking)=>{
    fold.riskTests=signalRiskTests(p,plan,ranking,fold,r.valuation,r.bp);
    fold.variants=signalDiversify(p,plan,ranking,fold,evidence,r.valuation,r.bp);
    fold.ladder=signalTargetLadder(p,m,plan,fold,r.valuation,r.bp);
    fold.scorecard=signalScorecard(p,m,plan,fold,r.valuation,r.bp);
    fold.contributions=signalContributions(p,plan,fold.results[0],r.valuation);
    fold.composition=Object.entries(plan.targets).map(([fill,[signal,weights]])=>{
     const data=evidence.get(signal)||new Map();
     const sources=Object.keys(weights).filter(k=>data.has(k)).map(k=>({code:k,source:data.get(k).source,available:data.get(k).available}));
     return {fill,signal,weights,sources,gearing:signalGearing(fill,weights,data),sectors:signalSectors(weights),overlap:signalOverlap(weights,data)};
    });
   });
   if(id!==generation)return;
   for(const f of folds){
    await pause();
    const [a,e,b]=f.results||[],days=p.days.slice(p.days.indexOf(f.test),p.days.indexOf(f.last)+1);
    f.diagnostics={fixed:signalFixed(p,m,r.settings,f,r.valuation,r.bp),direction:signalDirection(a,b),
     spy:signalFriction(a,b),equal:signalFriction(a,e),monthly:signalMonths(days,a,b)};
   }
   const cells=signalRanking(signalNeighbors(runs));
   status.textContent=grid.length+" combinations · "+runs.filter(x=>x.net.reason).length+" blocked · "+cells.filter(x=>x.rank).length+" ranked · "+folds.length+" test windows.";
   const matched=signalMatched(folds),stability=signalStability(folds);
   const download=document.createElement("button");download.type="button";download.textContent="Download grid report";
   download.onclick=()=>downloadSignalReport(signalReport(r,cells,folds,matched,stability));
   out.append(download);
   if(folds.length){
    const continuous=document.createElement("section");continuous.id="sigContinuous";out.append(continuous);
    mountSignalWeights(continuous,weights=>signalContinuous(p,m,folds,r,weights),{
     data:signalDataHash,menu:r.menu,valuation:r.valuation,bp:r.bp,frequency:r.settings.frequency,
     winners:folds.map(f=>({test:f.test,last:f.last,settings:f.winner})),units:"Fractional returns, fees per initial unit. Trailing month-end windows of 36 and 60 months."
    },{panel:p,menu:m});
    text("h3","Strategy comparison");
    text("p","Only complete paired windows receive a rank. Rank uses the worst annualized edge over buy-and-hold SPY, then the median edge. This retrospective measure favors downside protection relative to SPY. Fees are per $10,000 of starting wealth.");
    if(r.settings.rule==="momentum")text("p","Relative momentum uses the training winner. Absolute SPY holds SPY only when its momentum exceeds BIL. Dual momentum sends each selected allocation that fails the same hurdle to BIL.");
    for(const name of ["Absolute SPY","Dual momentum"]){
     const items=folds.map(f=>f.scorecard?.rows.find(x=>x.id===name)).filter(x=>x?.net);
     if(items.length)text("p",name+" redirected weight to BIL at "+items.reduce((n,x)=>n+x.switches,0)+" of "+items.reduce((n,x)=>n+x.fills,0)+" eligible fills.");
    }
    const card=table(["Rank","Strategy","Windows","Median CAGR","Median vol","Worst drawdown","Median fees","Wins vs SPY","Median edge (pp)","Worst edge (pp)"]);
    for(const x of signalStandings(folds))card([x.rank??"—",x.name,x.n+" / "+folds.length,fmt(x.cagr),fmt(x.vol),fmt(x.drawdown==null?null:-x.drawdown),
     x.fees==null?"—":"$"+(x.fees*10000).toFixed(2),x.id==="SPY"?"—":x.wins+" / "+x.matched,fmt(x.edge,""),fmt(x.worst,"")]);
    text("h4","What changed net CAGR?");
    text("p","Each step is a net CAGR difference in percentage points. Start with SPY, switch to the selected portfolio, apply the correlation screen, weight by inverse volatility, then target 10% with idle cash. The breakdown depends on this order.");
    const attribution=table(["Test","Selection","Correlation","Sizing","Exposure timing","Total vs SPY"]);
    for(const f of folds){
     const a=f.scorecard?.bridge;
     attribution(a&&!a.reason?[f.test,...[a.selection,a.screen,a.sizing,a.timing,a.total].map(v=>fmt(v,""))]:[f.test,a?.reason||f.reason||"Unavailable"]);
    }
    const detail=document.createElement("details"),heading=document.createElement("summary");
    heading.textContent="Strategy results and exclusions by window";detail.append(heading);out.append(detail);
    const lines=table(["Test","Strategy","Net CAGR","Drawdown","Turnover","Fees per $10k"],detail);
    for(const f of folds)for(const x of f.scorecard?.rows||[{name:"No eligible run",reason:f.reason||"Unavailable"}])lines([f.test,x.name,x.reason||fmt(x.net?.cagr),fmt(-x.net?.drawdown),fmt(x.net?.turnover),x.net?"$"+(10000*x.net.fees).toFixed(2):"—"]);
   }
   const ties=cells.flatMap(c=>(c.ties||[]).map(t=>["Full grid",label(c.s),t.fill,t.included,t.excluded,t.gap.toExponential(2)]));
   for(const f of folds)for(const t of f.ties||[])ties.push(["Test "+f.test,label(f.winner),t.fill,t.included,t.excluded,t.gap.toExponential(2)]);
   if(ties.length){
    text("h3","Near ties at the selection boundary");
    text("p","Adjacent scores within 1e−12 can change order with rounding. These flags leave selections unchanged.");
    const show=table(["Scope","Sessions / positions","Fill","Selected","Excluded","Absolute gap"]);
    for(const t of ties)show(t);
   }
   text("h3","Sensitivity and robustness");
   text("p","Neighbor changes show the lowest and highest change in net CAGR for one step along either axis. Rank uses the worst CAGR at "+Math.min(100,r.bp+10)+" bp per side across the setting and its immediate neighbors. Incomplete neighborhoods stay unranked. Open a row to inspect or save it.");
   if(r.bp===100)text("p","At the 100 bp limit there is no higher cost to test. Rankings are disabled.");
   const add=table(["Rank","Sessions / positions","Net CAGR","Drawdown","Neighbors","Low Δ (pp)","High Δ (pp)","Stressed CAGR","Worst stressed CAGR","Inspect"]);
   for(const c of cells){
    const row=add([c.rank??"—",label(c.s),c.net.reason||fmt(c.net.cagr),fmt(-c.net.drawdown),c.coverage,fmt(c.minChange,""),fmt(c.maxChange,""),c.high?.reason||fmt(c.high?.cagr),fmt(c.floor)]);
    const cell=row.insertCell();
    if(!c.net.reason){
     const b=document.createElement("button");b.type="button";b.textContent="Open";
     b.onclick=()=>open({...r,settings:c.s});cell.append(b);
    }
   }
   text("h3","Walk-forward validation");
   text("p","Select the highest net CAGR over 24 months, then test the next 12 months independently. Ties favor smaller drawdowns, shorter lookbacks and fewer positions. Blocked tests keep their original winner. Partial windows are omitted.");
   if(!folds.length){text("p","Choose at least 36 full months.");return;}
   text("h4","Matched test windows");
   const result=table(["Benchmark","Wins / matched","Losses","Ties","Unavailable","Median edge (pp)","Worst edge (pp)"]);
   for(const x of matched)result([x.name,x.wins+" / "+x.matched,x.losses,x.ties,x.missing,fmt(x.median,""),fmt(x.worst,"")]);
   text("p","Edges compare net CAGR in the same window. Differences within 1e−12 count as ties.");
   text("h4","Selection stability");
   text("p",stability.changes+" changes across "+stability.adjacent+" adjacent selections · "+stability.missing+" missing winners · "+stability.single+" single-candidate windows · "+stability.blocked+" blocked tests after selection. Training winners count even if the following test is blocked.");
   const winners=table(["Sessions / positions","Times selected"]);
   for(const entry of Object.entries(stability.counts))winners(entry);
   text("h4","Diversification against the selected strategy");
   text("p","Each test freezes the original training winner, dates, costs and valuation. Mapped caps limit each known sector and economic family to 40% of target weight. Unmapped funds remain eligible. Correlation rejects pairs above +0.80 over 63 prior sessions and requires complete, varying returns.");
   text("p","Known exclusions remove flagged leveraged, inverse and conflicting products. Known multiples only also removes unknowns. Combined applies mapped caps, correlation and known exclusions. Positive drawdown relief means a smaller loss. Coverage columns average target weights across fills. These retrospective tests follow inspection of earlier losses.");
   const aggregate=table(["Screen","Matched / total","CAGR wins","Median edge (pp)","Median relief (pp)","Unchanged windows"]);
   for(const s of signalScreenSummary(folds))aggregate([s.name,s.n+" / "+folds.length,s.wins,fmt(s.edge,""),fmt(s.relief,""),s.unchanged]);
   const variants=table(["Test","Screen","Base CAGR","Screen CAGR","Edge (pp)","Drawdown","Relief (pp)","Changed fills","Unknown multiple","No sector","No group"]);
   for(const f of folds){
    if(!f.variants?.length){variants([f.test,f.reason||f.results?.[0]?.reason||"Baseline unavailable"]);continue;}
    for(const v of f.variants)variants([f.test,v.name,fmt(f.results[0].cagr),v.reason||fmt(v.net.cagr),fmt(v.edge,""),fmt(-v.net?.drawdown),fmt(v.relief,""),v.changes??"—",fmt(v.unknown),fmt(v.noSector),fmt(v.unmapped)]);
   }
   text("h4","Correlation and risk controls");
   text("p","The nine correlation tests change the trailing window and maximum correlation. Sizing and the 10% annual volatility target use 63 prior sessions. The target leaves excess capital in zero-return cash without borrowing. Combined sizing starts from the 63-session, +0.80 screen.");
   text("p","Each row compares the same test windows and fees against the original selected strategy. Medians exclude blocked pairs. Cash is averaged at fills within each window. Costs do not change training winners or target orders.");
   const risk=table(["Rule","bp","Matched / total","Wins","Median edge (pp)","Median relief (pp)","Median realized vol","Median cash","Peak ETF weight"]);
   const grouped=new Map();
   for(const f of folds)for(const x of f.riskTests||[]){
    const key=x.name+"|"+x.bp;
    if(!grouped.has(key))grouped.set(key,[]);
    grouped.get(key).push(x);
   }
   for(const rows of grouped.values()){
    const {name,bp}=rows[0],valid=rows.filter(x=>x.net);
    const median=fn=>{
     const v=valid.map(fn).sort((a,b)=>a-b),n=v.length;
     return n?(v[Math.floor(n/2)]+v[Math.floor((n-1)/2)])/2:null;
    };
    risk([name,bp,valid.length+" / "+folds.length,valid.filter(x=>x.edge>1e-12).length,
     fmt(median(x=>x.edge),""),fmt(median(x=>x.relief),""),fmt(median(x=>x.net.volatility)),fmt(median(x=>x.meanCash)),fmt(Math.max(...valid.map(x=>x.maxWeight)))]);
   }
   const tests=document.createElement("details"),title=document.createElement("summary");
   title.textContent="Risk results and blocked tests by window";tests.append(title);out.append(tests);
   const trial=table(["Test","Rule","bp","Base CAGR","Net CAGR","Drawdown","Turnover","Cash","Scaled fills","Fees per $10k","Base fees per $10k"],tests);
   for(const f of folds)for(const x of f.riskTests||[])trial([f.test,x.name,x.bp,fmt(x.control?.cagr),
    x.reason||fmt(x.net.cagr),fmt(-x.net?.drawdown),fmt(x.net?.turnover),fmt(x.meanCash),
    x.net?x.scaled+" / "+x.fills:"—",x.net?(x.net.fees*10000).toFixed(2):"—",x.control?(x.control.fees*10000).toFixed(2):"—"]);
   text("h4","Matched volatility targets");
   text("p","Selected uses the training winner. Combined applies the 63-session, +0.80 filter and inverse volatility. Each portfolio aims for the same annual risk before reserve returns, without borrowing. Realized volatility can differ. Exposure SPY matches the weight outside the reserve at each fill. Total reserve includes BIL selected by the rule when BIL is the reserve.");
   text("p","Idle earns zero. BIL invests the reserve in the ETF with trading costs, subject to eligibility and strict returns. Edges compare net CAGR against SPY with the same reserve treatment. Ratios use a zero hurdle. Recovery counts sessions from the deepest trough back to its peak.");
   const select=document.createElement("select");select.setAttribute("aria-label","Risk comparison window");
   for(const f of folds)select.add(new Option(f.test+" – "+f.last));
   out.append(select);
   const results=document.createElement("div");out.append(results);
   const ratio=x=>Number.isFinite(x)?x.toFixed(2):"—";
   select.onchange=()=>{
    results.replaceChildren();
    const f=folds[select.selectedIndex];
    if(!f.ladder?.length){results.textContent=f.reason||f.results?.[0]?.reason||"Unavailable";return;}
    const line=table(["Target","Reserve","Rule","Net CAGR","Realized vol","Drawdown","Mean total reserve","Vol gap vs SPY (pp)","vs target SPY (pp)","vs exposure SPY (pp)","Sharpe","Sortino","Calmar","Recovery","Peak to recovery or end"],results);
    for(const x of f.ladder){
     const n=x.net;
     line([fmt(x.target),x.reserve,x.name,x.reason||fmt(n?.cagr),fmt(n?.volatility),fmt(-n?.drawdown),fmt(x.totalReserve),fmt(x.volGap,""),
      fmt(x.targetEdge,""),x.exposureReason||fmt(x.exposureEdge,""),ratio(n?.sharpe),ratio(n?.sortino),ratio(n?.calmar),
      !n?"—":n.recovery??("Open · "+n.elapsed+" elapsed"),n?.underwater??"—"]);
    }
   };
   select.onchange();
   text("h4","Where the gap came from");
   text("p","Gross edge plus the difference in fee impact equals the net CAGR edge. All three use percentage points. The fixed control uses the displayed "+label(r.settings)+" settings in every test. Changing settings can reflect both the candidate grid and the selection rule.");
   const costs=table(["Test","Against","Gross edge","Strategy drag","Benchmark drag","Fee effect","Net edge"]);
   for(const f of folds)for(const [key,name] of [["spy","SPY"],["equal","Equal universe"]]){
    const x=f.diagnostics[key];
    costs([f.test,name,fmt(x?.gross,""),fmt(x?.strategyDrag,""),fmt(x?.benchmarkDrag,""),fmt(x?.cost,""),fmt(x?.net,"")]);
   }
   const member=grid.some(s=>s.count===r.settings.count&&s.lookback===r.settings.lookback);
   if(!member)text("p","The fixed setting is outside the grid. This comparison also changes the available parameters.");
   const fixed=table(["Test","Same setting?","Fixed CAGR","Selected minus fixed (pp)"]);
   for(const f of folds){
    const x=f.diagnostics.fixed;
    fixed([f.test,x.sameSetting==null?"—":x.sameSetting?"Yes":"No",x.reason||fmt(x.cagr),fmt(x.edge,"")]);
   }
   text("p","Dollar gaps per $10,000 invested versus SPY. Entry plus up, down and flat days sum to the ending wealth difference. Each month measures the change in that same difference. These are two views of the same result.");
   const money=x=>Number.isFinite(x)?"$"+(10000*x).toFixed(2):"—";
   const parts=table(["Test","Entry","SPY up","SPY down","Flat","End gap","Months losing ground","Worst month","Month gap"]);
   for(const f of folds){
    const {direction:d,monthly:y}=f.diagnostics;
    parts([f.test,money(d?.entry),money(d?.up),money(d?.down),money(d?.flat),
     money(d?f.results[0].nav-f.results[2].nav:null),y?y.negative+" / "+y.months.length:"—",y?.worst.month??"—",money(y?.worst.gap)]);
   }
   const details=document.createElement("details"),summary=document.createElement("summary");
   summary.textContent="Monthly wealth gaps against SPY";details.append(summary);out.append(details);
   const month=table(["Month","Opening gap","Closing gap","Change"],details);
   for(const f of folds){
    const rows=f.diagnostics.monthly?.months;
    if(!rows)month([f.test,"—","—","Unavailable"]);
    else for(const row of rows)month([row.month,money(row.opening),money(row.closing),money(row.gap)]);
   }
   text("h4","Fund contributions and exposure");
   text("p","Monthly contributions use actual portfolio dollars before direct trading fees. The composition table describes scheduled targets, including blocked valuations. Sector labels group fund mandates retrospectively. Unknown weights are unclassified.");
   const selector=document.createElement("select");selector.setAttribute("aria-label","Contribution month");
   const periods=folds.flatMap(f=>f.contributions||[]);
   if(periods.length){
    for(const row of periods)selector.add(new Option(row.month,row.month));
    const worst=folds.map(f=>f.diagnostics.monthly?.worst).filter(Boolean).sort((a,b)=>a.gap-b.gap)[0];
    if(worst)selector.value=worst.month;
    out.append(selector);
    const area=document.createElement("div");out.append(area);
    selector.onchange=()=>{
     area.replaceChildren();
     const row=periods[selector.selectedIndex],line=table(["ETF or item","Change per $10,000"],area);
     for(const [code,value] of Object.entries(row.byFund).sort((a,b)=>a[1]-b[1]))line([code,money(value)]);
     line(["Trading fees",money(-row.fees)]);line(["Net portfolio change",money(row.closing-row.opening)]);
    };
    selector.onchange();
   }
   text("p","Leveraged and inverse weights may overlap. A dash means no evidence. Mean and largest shared constituent weights use only covered pairs. Conflicting leverage evidence counts as unknown. Imported snapshots are user supplied.");
   const exposure=table(["Fill","Largest mapped sector","Weight","Unmapped","Leveraged","Inverse","Target unknown","Flags","Pairs covered","Mean covered","Most overlap"]);
   for(const f of folds)for(const x of f.composition||[]){
    const {sectors:s,gearing:g,overlap:o}=x,h=o.highest;
    exposure([x.fill,s.leaders.join(" / ")||"—",fmt(s.weight),fmt(s.unknown),g.unknown>=1-1e-10?"—":fmt(g.leveraged),
     g.unknown>=1-1e-10?"—":fmt(g.inverse),fmt(g.unknown),g.flags.map(y=>y.code+" "+y.multiple+"×").concat(g.conflicts.map(y=>y.code+" conflict")).join(", ")||"—",
     o.matched+" / "+o.possible,fmt(o.mean),h?h.a+" + "+h.b+" "+fmt(h.shared):"—"]);
   }
   text("h4","Training and test details");
   const line=table(["Training","Valid trials","Sessions / positions","Train CAGR","Lead over second (pp)","Test","Test CAGR","Drawdown","Equal CAGR","SPY CAGR"]);
   for(const f of folds){
    const [a,e,b]=f.results||[];
    line([f.train+" – "+f.cut,f.valid+"/"+grid.length,f.winner?label(f.winner):"—",fmt(f.score),fmt(f.margin,""),f.test+" – "+f.last,
     f.reason||a?.reason||fmt(a?.cagr),fmt(-a?.drawdown),e?.reason||fmt(e?.cagr),b?.reason||fmt(b?.cagr)]);
   }
  }catch(e){if(id===generation)status.textContent=e.message;}
  finally{if(id===generation)button.disabled=false;}
 };
 return clear;
};
