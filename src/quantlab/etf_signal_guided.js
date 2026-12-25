"use strict";
globalThis.mountSignalGuide=function(root,pack,labels){
 root.innerHTML='<details><summary>Guided strategy search</summary><p>Search four rules or fix one rule with one lookback and position count. The final two years evaluate the training winner or the fixed rule. Strict pricing, equal position weights, no skip or retention buffer.</p><div class="grid"><label>Search universe<select><option value="joined">Nine sectors · 2001–2020</option></select></label><label>Lookbacks (sessions)<input value="21,63,126" maxlength="60"></label><label>Position counts<input value="2,3" maxlength="60"></label><label>Schedule<select><option value="monthly">Monthly</option><option value="quarterly">Quarterly</option></select></label><label>Cost per side (bp)<input type="number" min="0" max="100" step="any" value="5"></label></div><button type="button">Search strategies</button><p role="status"></p><div class="output"></div><div class="plot" hidden></div></details>';
 const [universe,schedule]=root.querySelectorAll("select"),[looks,sizes,cost]=root.querySelectorAll("input"),button=root.querySelector("button");
 const status=root.querySelector("p[role]"),out=root.querySelector(".output"),chart=mountSignalChart(root.querySelector(".plot"));
 for(const [k,v] of Object.entries(labels))universe.add(new Option(v,k));
 const names={momentum:"Momentum",volatility:"Low volatility",reversal:"Reversal",downside:"Low downside deviation"};
 const mode=add("select","",add("label","Rule selection",root.querySelector(".grid")));
 mode.add(new Option("Search four rules",""));
 for(const [rule,title] of Object.entries(names))mode.add(new Option("Fixed · "+title,rule));
 let previousGrid;
 mode.oninput=()=>{
  clear();invalidate();
  if(mode.value&&!previousGrid){
   previousGrid=[looks.value,sizes.value];
   for(const field of [looks,sizes])field.value=field.value.split(",")[0].trim();
  }else if(!mode.value&&previousGrid){
   [looks.value,sizes.value]=previousGrid;previousGrid=null;
  }
 };
 const label=s=>names[s.rule]+" · "+s.lookback+" sessions · "+s.count+" positions";
 const pct=x=>Number.isFinite(x)?(100*x).toFixed(2)+"%":"—";
 let generation=0,pinned=null;
 function clear(){generation++;out.replaceChildren();status.textContent="";button.disabled=false;chart(null);}
 for(const e of [universe,schedule,looks,sizes,cost])e.oninput=clear;
 function add(tag,value,parent=out){const el=document.createElement(tag);el.textContent=value;parent.append(el);return el;}
 function table(headers,parent=out){
  const box=add("div","",parent);box.className="scroll";
  const t=add("table","",box),h=t.createTHead().insertRow(),body=t.createTBody();
  headers.forEach(v=>add("th",v,h));
  return values=>{const tr=body.insertRow();values.forEach(v=>tr.insertCell().textContent=v);};
 }
 for(const [key,[name]] of Object.entries(signalSearchBaskets))universe.add(new Option(name+" · 2011–2020",key));
 const search=signalWarmSearch();
 universe.add(new Option("Custom ETF basket · 2011–2020","custom"));
 const basket=document.createElement("div");basket.hidden=true;button.before(basket);
 const entry=add("label","Basket tickers",basket),tickers=add("input","",entry);
 tickers.maxLength=1200;tickers.placeholder="SPY EFA GLD TLT";tickers.oninput=clear;
 add("p","Use up to 100 distinct symbols from the broad discovery universe. Each decision uses only eligible members. Eligibility alone does not guarantee usable signals or execution prices.",basket);
 const year=(title,value)=>{
  const select=add("select","",add("label",title,basket));
  for(let y=2011;y<=2020;y++)select.add(new Option(String(y),String(y)));
  select.value=String(value);select.oninput=clear;return select;
 };
 const firstYear=year("First study year",2011),lastYear=year("Last study year",2020);
 add("p","Choose at least five years. Warm-up is inside the window. The final two years are evaluation. Finder dates cover the entire cache.",basket);
 const resetFinder=mountPeerFinder(basket,pack.menus.broad,tickers,add);
 const tools=document.createElement("div");button.after(tools);tools.hidden=true;
 const inspect=add("button","Check basket before search",tools);inspect.type="button";
 const find=add("button","Find longest ready window",tools);find.type="button";
 const suggestion=add("div","",tools);
 let scan=0;
 find.onclick=async()=>{
  const token=++scan;
  suggestion.replaceChildren();
  const note=add("p","Checking windows…",suggestion);
  try{
   const result=await signalFindWindow(pack,tickers.value,looks.value,sizes.value,schedule.value,cost.valueAsNumber,async n=>{
    await new Promise(resolve=>setTimeout(resolve,0));
    if(token!==scan)throw Error("Cancelled");
    note.textContent="Checking window "+n+" of 21…";
   },mode.value);
   if(token!==scan)return;
   if(!result.start){note.textContent="No window passed. First blocker across "+result.tried+" windows · warm-up "+result.failed.warmup+" · empty membership "+result.failed.membership+" · signal shortfall "+result.failed.signals+" · benchmark pricing "+result.failed.benchmarks+".";return;}
   note.textContent="Longest passing window · "+result.start+"–"+result.end+". Most recent wins ties. Checks include evaluation coverage. The chosen strategy still needs a strict price replay.";
   const use=add("button","Apply suggested years",suggestion);use.type="button";
   use.onclick=()=>{
    firstYear.value=String(result.start);lastYear.value=String(result.end);
    clear();invalidate();inspect.click();
   };
  }catch(e){if(token===scan)note.textContent=e.message;}
 };
 const preview=add("div","",tools);
 const clearShelf=mountBasketShelf(tools,pack,tickers,add);
 function invalidate(){scan++;suggestion.replaceChildren();preview.replaceChildren();clearShelf();}
 for(const input of [tickers,looks,sizes,schedule,cost,universe,firstYear,lastYear])input.addEventListener("input",invalidate);
 inspect.onclick=()=>{
  preview.replaceChildren();
  try{
   const review=signalBasketReview(pack,tickers.value,looks.value,sizes.value,schedule.value,+firstYear.value,+lastYear.value,cost.valueAsNumber,mode.value);
   if(review.empty)add("p","Search blocked · no eligible members on "+review.empty+". Add a member covering that month.",preview);
   add("p",review.decisions+" scheduled decisions after warm-up. Counts check prior signal data only. Execution prices and held positions are checked during replay.",preview);
   const row=table(["Lookback","Positions","Fewest valid signals","Training shortfalls","Evaluation shortfalls","First shortfall"],preview);
   for(const r of review.rows)row([r.lookback,r.count,r.minimum,r.training,r.evaluation,r.first||"—"]);
   if(review.shortfalls.length){
    add("h4","First shortfall by configuration",preview);
    const cause=table(["Decision","Signal through","Lookback","Needed","Valid","Outside membership","First missing return per eligible ETF"],preview);
    for(const v of review.shortfalls)cause([v.date,v.through,v.lookback,v.count,v.valid,v.absent.join(", ")||"—",v.missing.join(", ")||"—"]);
   }
   const controls=table(["Strict checks","Start","End","Equal universe","SPY"],preview);
   for(const v of review.controls)controls([v.phase,v.start,v.end,v.equal.reason||"Passed",v.spy.reason||"Passed"]);
   const gaps=add("details","",preview);add("summary","Ticker coverage in study window",gaps);
   add("p","Missing strict returns count all sessions, including periods outside eligibility. They block only calculations that require them.",gaps);
   const coverage=table(["ETF","Eligible months","First","Last","Interior gaps","Missing returns","First missing"],gaps);
   for(const v of review.gaps)coverage([v.code,v.count,v.first||"—",v.last||"—",v.gaps.join(", ")||"—",v.missing,v.firstMissing||"—"]);
   const details=add("details","",preview);
   add("summary","Monthly eligibility changes",details);
   add("p","Opening members and changes in eligibility, including months without a scheduled trade.",details);
   const change=table(["Decision","Eligible","Joined","Left"],details);
   for(const v of signalPeerChanges(review.menu))change([v.day,v.count,v.entered.join(", ")||"—",v.left.join(", ")||"—"]);
  }catch(e){add("p",e.message,preview);}
 };
 const info=document.createElement("p");button.before(info);
 function describe(){
  invalidate();tools.hidden=basket.hidden=universe.value!=="custom";if(basket.hidden)resetFinder();
  info.textContent=Object.hasOwn(signalSearchBaskets,universe.value)?
   "Retrospective basket · "+signalSearchBaskets[universe.value][1]+". Only members eligible at each decision enter the equal benchmark.":"";
 }
 universe.oninput=()=>{clear();describe();};
 function apply(c){
  if(mode.value!==(c.fixed||""))previousGrid=null;
  mode.value=c.fixed||"";
  const list=signalBasketList(c.key);
  if(list){tickers.value=list;const spec=signalWindowSpec(c.key);firstYear.value=String(spec.start);lastYear.value=String(spec.end);}
  universe.value=list?"custom":c.key;schedule.value=c.frequency;looks.value=c.looks;sizes.value=c.sizes;cost.value=c.bp;describe();
 }
 const allocationState={pin:null,rows:[]};
 const restore=document.createElement("label"),file=document.createElement("input");
 restore.textContent="Replay allocation JSON";file.type="file";file.accept=".json";
 restore.append(file);button.after(restore);
 file.onchange=async()=>{
  const selected=file.files[0];file.value="";
  if(!selected)return;
  clear();const token=generation;
  try{
   const imported=await readFundFile(selected);
   if(token===generation)await launch(imported.config,imported.search,null,imported);
  }catch(e){if(token===generation)status.textContent=e.message;}
 };
 const groupLabel=document.createElement("label"),groupFile=document.createElement("input");
 groupLabel.textContent="Replay comparison JSON";groupFile.type="file";groupFile.accept=".json";
 groupLabel.append(groupFile);restore.after(groupLabel);
 groupFile.onchange=async()=>{
  const chosen=groupFile.files[0];groupFile.value="";
  if(chosen)await reopen(chosen);
 };
 allocationState.save=mountGroupShelf(groupLabel,add,reopen);
 async function reopen(chosen,unchanged){
  clear();const token=generation;
  status.textContent="Checking every allocation against the loaded data…";
  try{
   const {result,verify}=await signalOpenGroup(chosen,pack,label,()=>token===generation&&root.contains(button),unchanged);
   if(token===generation)await launch(result.config,result.search,verify,result);
  }catch(e){if(token===generation)status.textContent=e.message;}
 };
 const save=signalSearchShelf(button,launch);
 signalSearchShortcuts(root.querySelector(".grid"),launch);
 button.onclick=()=>launch({key:universe.value,frequency:schedule.value,looks:looks.value,sizes:sizes.value,bp:cost.valueAsNumber,...(mode.value?{fixed:mode.value}:{})});
 async function launch(config,expected,verifyRecord,imported){
  clear();const id=generation;
  const pause=async()=>{await new Promise(resolve=>setTimeout(resolve,0));if(id!==generation||!root.contains(button))throw Error("Cancelled");};
  const start=performance.now();
  button.disabled=true;status.textContent="Testing each training configuration…";
  try{
   verifyRecord?.();
   if(config.key==="custom"&&!expected)config.key=signalWindowKey(tickers.value,+firstYear.value,+lastYear.value);
   if(config.key==="custom"||(!signalBasketList(config.key)&&!Array.from(universe.options).some(o=>o.value===config.key)))throw Error("Unknown search universe.");
   if(!expected)apply(config);
   const {panel,menu}=imported?.verifiedSearch??signalSearchUniverse(pack,config.key);
   const {r,cycles,warm}=imported?.verifiedSearch??await search(panel,menu,config,pause,!!expected,pack);
   if(id!==generation)return;
   const check=await signalMemoCheck({data:signalDataHash,config,r,cycles});
   if(id!==generation)return;
   verifyRecord?.();
   if(expected&&expected!==check)throw Error("Replay differs from saved search. Results withheld.");
   const verified=imported?.rows?.[0].record??(imported?await verifyFundImport(imported,panel,menu,r):null);
   if(id!==generation)return;
   if(expected)apply(config);
   add("h4",r.winner?label(r.winner):"Search blocked");
   add("p",panel.days.length+" cached sessions · train "+r.start+" – "+r.cut+" · evaluate "+r.test+" – "+r.end+". Each period starts fresh after warm-up. Repeated searches reuse the same evaluation dates.");
   if(config.fixed)add("p","Fixed rule · no training selection.");
   if(r.runnerUp)add("p","Training lead over "+label(r.runnerUp)+" · "+(100*r.lead).toFixed(3)+" pp. No substitution if the winner fails evaluation.");
   if(r.first)add("p","First evaluation target · "+r.first.fill+" using data through "+r.first.signal+" · "+r.first.selected.map(x=>x.code).join(", "));
   if(r.reason)add("p",r.reason);
   if(r.results){
    const row=table(["Evaluation","Net CAGR","Drawdown","Turnover","Fees per $10k","End per $10k"]);
    const lines=r.results.map((v,i)=>[["Selected","Equal universe","SPY"][i],v]);
    for(const [name,v] of lines)row([name,v.reason||pct(v.cagr),pct(-v.drawdown),pct(v.turnover),v.reason?'—':(v.fees*10000).toFixed(2),v.reason?"—":(v.nav*10000).toFixed(2)]);
    chart(r.days,lines);
   }
   if(r.winner){
    for(const phase of ["Training","Evaluation"]){
     const rows=cycles.filter(c=>c.period===phase);
     if(!rows.length)add("p",phase+" cycle comparison unavailable · paired strategy and SPY paths required.");
    }
   }
   if(cycles.length){
    const box=add("details","");add("summary","Market cycles vs SPY",box);
    add("p","Daily means in basis points after costs, excluding each starting observation. Prior SPY trend over 126 sessions and annualized volatility over 63 sessions (high at 20% or more). Training includes selection bias. Only available paired periods appear.",box);
    const row=table(["Period","Prior SPY state","Days","Episodes","Selected","SPY","Difference","Win rate"],box);
    add("p","A win means the strategy beat SPY that day. Episodes count uninterrupted runs of the same state. Short episodes may be noisy.",box);
    for(const c of cycles)row([c.period,c.state,c.n,c.episodes,...[c.mean,c.spy,c.edge].map(v=>(v*10000).toFixed(2)),pct(c.winRate)]);
   }
   if(r.results&&!r.reason){
    const plan=signalFamilyPlan(panel,menu,{...r.winner,start:r.test,end:r.end});
    const peers=signalDatedPeers(plan,menu.requested),changes=signalGuideRotation(plan);
    const group=title=>{
     const box=add("details","");add("summary",title,box);return box;
    };
    const cadence=group("Monthly vs quarterly");
    add("p","Same rule, evaluation dates and fee rate. The alternate schedule is an exploratory sensitivity check. Neither schedule is reselected.",cadence);
    const compare=table(["Schedule","Fills","Net CAGR","Drawdown","Turnover","Fees per $10k","Equal CAGR","SPY CAGR"],cadence);
    for(const v of signalGuideCadence(panel,menu,r,config.bp)){
     if(v.reason){compare([v.frequency,v.reason]);continue;}
     const s=v.selected;
     compare([v.frequency,v.fills,s.reason||pct(s.cagr),pct(-s.drawdown),pct(s.turnover),s.reason?"—":(s.fees*10000).toFixed(2),v.equal.reason||pct(v.equal.cagr),v.spy.reason||pct(v.spy.cagr)]);
    }
    const coverage=group("Dated eligibility");
    add("p","Eligible counts the dated universe. Valid requires a usable signal for the selected rule. Exclusions list requested basket members outside that universe.",coverage);
    const peer=table(["Decision","Eligible","Valid","Missing signals","Basket exclusions"],coverage);
    for(const d of peers)peer([d.date,d.eligible,d.valid,d.missing,d.absent.join(", ")||"—"]);
    const trades=group("Rebalance history");
    add("p",changes.length+" decisions · "+changes.slice(1).reduce((sum,d)=>sum+d.entries.length,0)+" replacements after entry. Ranked targets at each close. Entries and exits show changes in membership. Retained positions can also trade.",trades);
    const rotation=table(["Signal through","Fill","Ranked targets","Each","Entered","Exited"],trades);
    for(const d of changes)rotation([d.signal,d.date,d.ranks.join(", "),pct(d.weight),d.entries.join(", ")||"—",d.exits.join(", ")||"—"]);
    const funding=group("Fund the strategy from SPY");
    add("p","The remainder stays in SPY. Each mix resets at the selected rebalance dates. Fees apply to net ETF trades, including entry. The 0% reference holds SPY throughout. These scenarios reuse evaluation data.",funding);
    const funded=table(["Strategy share","Net CAGR","Drawdown","Volatility","Turnover","Fees per $10k","End vs SPY per $10k"],funding);
    const mixes=signalFundedGuide(panel,plan,config.bp),base=mixes[0].net;
    for(const {share,net:v} of mixes)funded([pct(share),v.reason||pct(v.cagr),pct(-v.drawdown),pct(v.volatility),pct(v.turnover),v.reason?"—":(v.fees*10000).toFixed(2),v.reason||base.reason?"—":((v.nav-base.nav)*10000).toFixed(2)]);
    const exposure=group("Target concentration");
    add("p","Direct ETF weights at rebalance, including SPY inside the strategy. Underlying security overlap and drift between trades are excluded.",exposure);
    const limits=table(["Strategy share","Min SPY","Max SPY","Largest ETF(s) at first peak","Weight","First at peak"],exposure);
    const recovery=group("Drawdown and recovery");
    add("p","Worst decline from a prior high. Fall and recovery are measured in sessions. Open declines count only through evaluation end. Entry capital is the balance before the initial trade.",recovery);
    const episodes=table(["Strategy share","Peak","Trough","Decline","Recovered","Fall","After trough","Total sessions"],recovery);
    const costs=group("Trading cost sensitivity");
    add("p","Ending dollars per $10k at zero cost, the chosen cost and up to 10 bp more per side (100 bp ceiling). Targets stay fixed. Drag includes lost compounding.",costs);
    const dollars=table(["Strategy share","Zero fees",config.bp+" bp","Drag","Stress bp","Stress end","Extra drag"],costs);
    const annual=group("Calendar returns vs SPY");
    add("p","One continuous evaluation account per mix. The first year includes entry fees. Differences are percentage points.",annual);
    const years=table(["Strategy share","First session","Last session","Net return","SPY","Difference (pp)"],annual);
    const spyYears=new Map(mixes[0].years?.map(v=>[v.year,v.change]));
    for(const mix of mixes){
     const share=pct(mix.share);
     if(mix.net.reason){
      for(const row of [limits,episodes,dollars,years])row([share,mix.net.reason]);
      continue;
     }
     const {low,high,max}=mix.exposure,e=mix.recovery,f=mix.costs;
     limits([share,pct(low),pct(high),mix.exposure.tied.join(', '),pct(max.value),max.date]);
     episodes([share,e.peak||"—",e.trough||"—",pct(-e.depth),e.recovered||(e.trough?"Open":"—"),e.fall,e.elapsed,e.total]);
     const cash=v=>(v*10000).toFixed(2);
     dollars([share,cash(f.gross),cash(f.base),cash(f.drag),f.high===config.bp?"At cap":f.high,cash(f.stress),cash(f.extra)]);
     for(const {year,first,last,change} of mix.years){
      const spy=spyYears.get(year);
      years([share,first,last,pct(change),pct(spy),Number.isFinite(spy)?((change-spy)*100).toFixed(2):"—"]);
     }
    }
    const custom=group("Custom allocation vs equal weight");
    add("p","Fund the same percentage of each rule from SPY at each scheduled fill. Equal weight uses all dated eligible members. SPY alone is buy and hold. Changing the allocation reuses the selected rule.",custom);
    const field=add("label","Strategy allocation (%)",custom);
    const percent=add("input","",field);
    Object.assign(percent,{type:"number",min:"0",max:"100",step:"any",value:"20"});
    const go=add("button","Compare allocation",custom);go.type="button";
    const output=add("div","",custom);
    let revision=0;
    percent.oninput=()=>{revision++;output.replaceChildren();};
    async function compareAllocation(replay){
     const token=++revision;output.replaceChildren();
     try{
      const share=replay?.report.share??signalCustomShare(percent.valueAsNumber);
      const accounts=replay?.report.accounts??signalFundControl(panel,plan,share,config.bp);
      const record=replay??await signalFundReport(config,check,r.winner,share,accounts);
      if(token!==revision||id!==generation)return;
      const cash=x=>(10000*x).toFixed(2);
      add("p","Target allocation · "+pct(share)+" strategy and "+pct(1-share)+" SPY before combining overlapping positions. "+r.test+" – "+r.end+" · "+config.bp+" bp per side.",output);
      const row=table(["Portfolio","Net CAGR","Drawdown","Volatility","Turnover","Fees per $10k","End per $10k"],output);
      const hold=signalFundHold(panel,plan,share,config.bp);
      for(const v of [...accounts,hold])row(v.reason?[v.model,v.reason]:[v.model,pct(v.cagr),pct(-v.drawdown),pct(v.volatility),pct(v.turnover),cash(v.fees),cash(v.nav)]);
      add("p","Buy and hold · initial equal universe plus SPY at the same split, with entry costs and no rebalancing. "+
       (hold.reason||accounts[0].reason?"":"Selected minus buy and hold · $"+cash(accounts[0].nav-hold.nav)+" per $10k."),output);
      const [selected,equal]=accounts;
      if(!selected.reason&&!equal.reason)add("p","Selected minus equal weight · $"+cash(selected.nav-equal.nav)+" per $10k at "+pct(share)+" allocation.",output);
      const edge=signalFundEdge(panel,plan,share,accounts);
      if(edge){
       add("p","Selected minus equal weight per $10k · before costs $"+cash(edge.gross)+" · subtract selected cost impact $"+cash(edge.selected)+" · add equal-weight cost impact $"+cash(edge.equal)+" · net $"+cash(edge.net)+". Impacts include compounding.",output);
      }
      if(!selected.reason&&!equal.reason){
       const relative=add("details","",output);
       add("summary","ETF contributions vs equal weight",relative);
       relative.ontoggle=()=>{
        if(!relative.open)return;
        relative.ontoggle=null;
        try{
         const rows=signalFundRelative(panel,plan,share,accounts);
         add("p","Net dollars per initial $10k, ordered from largest detractor to largest contributor. Zero includes absent holdings. Rounded rows may differ from the total.",relative);
         const line=table(["ETF","Selected","Equal","Difference"],relative);
         for(const v of rows)line([v.code,cash(v.selected),cash(v.equal),cash(v.change)]);
         line(["Total",cash(selected.nav-1),cash(equal.nav-1),cash(selected.nav-equal.nav)]);
        }catch(e){add("p",e.message,relative);}
       };
      }
      if(selected.ledger){
       mountFundPin(add("div","",output),allocationState,current,share,selected,add,table,pct,cash);
       const loss=add("details","",output);
       add("summary","Holdings and drawdown review",loss);
       loss.ontoggle=()=>{
        if(!loss.open)return;
        loss.ontoggle=null;
        const body=add("div","",loss);
        try{
         const history=signalFundDaily(panel,plan,share,config.bp);
         const breadth=signalFundBreadth(history.sessions);
         add("p","Effective ETF count · average "+breadth.average.toFixed(2)+" · minimum "+breadth.low.effective.toFixed(2)+" on "+breadth.low.day+" · maximum "+breadth.high.effective.toFixed(2)+" on "+breadth.high.day+". Reciprocal of summed squared closing weights. Does not measure underlying overlap.",body);
         const trades=add("button","Download ETF trades CSV",body);trades.type="button";
         const error=add("p","",body);
         trades.onclick=()=>{
          try{downloadSizeCSV(signalTradeCSV(signalTradeRows(history),record.check),record.check,"trades");}
          catch(e){error.textContent=e.message;}
         };
         const intervals=signalFundIntervals(panel,plan,history);
         const valid=intervals.filter(v=>v.trough);
         add("h4","Returns over the same decline",body);
         add("p","Each row uses one portfolio’s worst peak-to-trough dates. Recovery belongs to that portfolio. A decline starting from entry capital includes the initial purchase fee.",body);
         const period=table(["Decline in","Peak","Trough","Selected","Equal universe","SPY","Recovered"],body);
         for(const v of intervals)period(v.reason?[v.model,v.reason]:[v.model,v.peak,v.trough,...v.returns.map(pct),v.recovered||"Still below peak"]);
         const periodSelect=add("select","",add("label","Explain selected returns during decline in",body));
         for(const v of valid)periodSelect.add(new Option(v.model,v.model));
         periodSelect.parentElement.hidden=!valid.length;
         const attribution=add("div","",body);
         const impacts=valid.map(v=>signalFundLoss(history.sessions,v));
         const field=add("label","Holdings at close",body),picker=add("select","",field);
         for(const s of history.sessions)picker.add(new Option(s.day,s.day));
         picker.value=intervals[0].trough||history.days.at(-1);
         const holdings=add("div","",body);
         picker.onchange=()=>{
          holdings.replaceChildren();
          const s=history.sessions[picker.selectedIndex];
          add("p","After trading · $"+cash(s.nav)+" per initial $10k · last rebalance "+s.lastFill,holdings);
          const line=table(["ETF","Value","Weight","Last target","Drift (pp)"],holdings);
          for(const h of s.holdings)line([h.code,cash(h.value),pct(h.weight),pct(h.target),(100*(h.weight-h.target)).toFixed(3)]);
         };
         periodSelect.onchange=()=>{
          attribution.replaceChildren();
          const v=valid[periodSelect.selectedIndex];
          picker.value=v?.trough||history.days.at(-1);picker.onchange();
          if(!v)return;
          add("h4","Selected portfolio · "+v.peak+" to "+v.trough,attribution);
          add("p","Net change per initial $10k. Impact uses the selected portfolio balance at the start of this interval.",attribution);
          const line=table(["ETF","Before fees","Fees","Net","Impact (pp)"],attribution);
          const rows=impacts[periodSelect.selectedIndex];
          for(const r of rows)line([r.code,cash(r.gain),cash(r.fee),cash(r.net),(100*r.impact).toFixed(3)]);
          line(["Total",...["gain","fee","net"].map(k=>cash(rows.reduce((s,r)=>s+r[k],0))),(100*v.returns[0]).toFixed(3)]);
         };
         periodSelect.onchange();
         add("h4","Largest closing weight drift",body);
         add("p","Largest absolute departure from the most recent target for each held ETF. Positive drift means overweight. Closing positions include that day’s trades.",body);
         const drift=table(["ETF","Close","Last rebalance","Target","Weight","Drift (pp)"],body);
         for(const h of signalFundDrift(history.sessions))drift([h.code,h.day,h.lastFill,pct(h.target),pct(h.weight),(h.drift*100).toFixed(3)]);
        }catch(e){body.textContent=e.message;}
       };
       const rolling=add("details","",output);
       add("summary","Rolling returns vs benchmarks",rolling);
       rolling.ontoggle=()=>{
        if(!rolling.open)return;
        rolling.ontoggle=null;
        try{
         const rows=signalFundRolling(panel,plan,share,config.bp);
         add("p","Overlapping close-to-close periods start after entry. Differences are net cumulative returns in percentage points. A win requires beating the benchmark.",rolling);
         const line=table(["Benchmark","Sessions","Periods","Win rate","Mean (pp)","Worst (pp)","Worst start","Worst end","Selected in worst period","Benchmark in worst period"],rolling);
         for(const v of rows){
          const s=v.stats;
          line(s?[v.name,v.n,s.count,pct(s.winRate),(s.mean*100).toFixed(3),(s.worst*100).toFixed(3),s.start,s.end,pct(s.selectedReturn),pct(s.benchmarkReturn)]:[v.name,v.n,v.reason||"Insufficient history"]);
         }
        }catch(e){add("p",e.message,rolling);}
       };
       mountFundSet(add("div","",output),allocationState,current,record,add,table,pct,cash);
       const risk=add("details","",output);
       add("summary","Realized risk by ETF",risk);
       add("p","Each ETF’s daily gain or loss after fees is divided by prior portfolio wealth. Covariance with the portfolio determines its contribution to annualized volatility. Negative shares reduced risk over this period.",risk);
       const risks=signalFundRisk(panel,plan,share,selected);
       if(!risks.length)add("p","No measurable portfolio volatility.",risk);
       else{
        const riskRow=table(["ETF","Volatility contribution (pp)","Risk share"],risk);
        for(const v of risks)riskRow([v.code,(v.contribution*100).toFixed(3),pct(v.fraction)]);
        riskRow(["Total",(selected.volatility*100).toFixed(3),"100%"]);
       }
       const profit=add("details","",output);
       add("summary","Profit and loss by ETF",profit);
       add("p","Dollars per initial $10k. Gains and losses use actual positions before each trade. Trading fees are charged to the ETF traded.",profit);
       const contribution=table(["ETF","Before fees","Fees","Net"],profit);
       for(const v of signalFundProfit(panel,plan,share,selected))contribution([v.code,cash(v.gross),cash(v.fees),cash(v.net)]);
       contribution(["Total",cash(selected.nav-1+selected.fees),cash(selected.fees),cash(selected.nav-1)]);
       const ledger=add("details","",output);
       add("summary","Selected portfolio trade ledger",ledger);
       add("p","Dollars per initial $10k, after combining overlapping ETF orders. The first purchase uses starting capital.",ledger);
       add("p","Total purchases $"+cash(selected.ledger.reduce((s,t)=>s+t.buys,0))+" · sales $"+cash(selected.ledger.reduce((s,t)=>s+t.sells,0))+" · fees $"+cash(selected.fees)+". Turnover excludes entry.",ledger);
       const trade=table(["Signal","Fill","Buys","Sales","Cost","After trade"],ledger);
       for(const t of selected.ledger)trade([t.signal,t.date,cash(t.buys),cash(t.sells),cash(t.fee),cash(t.nav)]);
      }
      const download=add("button","Download allocation JSON",output);download.type="button";
      add("p","Report "+record.check.slice(0,12)+" · normalized per initial dollar. The checksum rounds numbers to ten decimal places.",output);
      download.onclick=()=>downloadFundReport(record);
     }catch(e){if(replay)throw e;if(token===revision){output.replaceChildren();add("p",e.message,output);}}
    };
    go.onclick=()=>compareAllocation(null);
    const current=signalGuideSnapshot(config,r,(config.fixed?"Fixed · ":"")+label(r.winner),check);
    if(imported){
     custom.open=true;percent.value=String(imported.share*100);
     const previous=allocationState.rows;
     if(imported.rows)allocationState.rows=imported.rows;
     try{await compareAllocation(verified);}
     catch(e){allocationState.rows=previous;throw e;}
     if(id!==generation)return;
    }
    const sizing=group("Compare allocation sizes");
    sizing.ontoggle=async()=>{
     if(!sizing.open)return;
     sizing.ontoggle=null;
     const progress=add("p","Replaying 21 allocations…",sizing);
     try{
      const {rows,spy}=await signalSizeGrid(panel,plan,config.bp,async step=>{
       await pause();progress.textContent="Replaying allocation "+(step+1)+" of 21…";
      },menu,r);
      if(id!==generation)return;
      progress.textContent="Same selected rule and evaluation dates. Each 5% step replaces more SPY. Limits flag observed results and target weights after combining duplicate positions. They do not change trades or select a winner.";
      const cash=x=>(x*10000).toFixed(2);
      const use=add("select","",add("label","Inspect a strategy share",sizing));
      use.add(new Option("Open a detailed comparison…",""));
      for(const row of rows)if(!row.net.reason)use.add(new Option(pct(row.share),String(Math.round(100*row.share))));
      use.onchange=async()=>{
       if(!use.value)return;
       const chosen=use.value;use.value="";
       custom.open=true;percent.value=chosen;
       await compareAllocation(null);
       if(id===generation)percent.focus();
      };
      mountSizeLimits(sizing,rows,add,pct,(parent,checks)=>{
       const line=table(["Share","Historical check","Net CAGR","Drawdown","Volatility","Turnover","Largest ETF target","First at peak","End per $10k","Vs equal per $10k"],parent);
       rows.forEach((row,i)=>{
        const a=row.net;
        line(a.reason?[pct(row.share),a.reason]:[pct(row.share),checks[i],pct(a.cagr),pct(-a.drawdown),pct(a.volatility),pct(a.turnover),row.code+" "+pct(row.largest),row.peak,cash(a.nav),row.equal.reason||cash(a.nav-row.equal.nav)]);
       });
      });
      const downloadGrid=add("button","Download sizing CSV",sizing);downloadGrid.type="button";
      downloadGrid.onclick=()=>downloadSizeCSV(signalSizeCSV(rows,r,config,check),check);
      add("p","CSV includes all sizes, including blocked rows. Returns and weights are fractions. Wealth and fees are per initial dollar.",sizing);
      const calendar=add("details","",sizing);add("summary","Allocation returns by year",calendar);
      add("p","Balances carry across years. The first period includes the initial purchase fee.",calendar);
      const yearLine=table(["Share","First session","Last session","Selected","Equal","SPY","Vs equal (pp)"],calendar);
      for(const v of rows){
       if(v.net.reason)yearLine([pct(v.share),v.net.reason]);
       for(const y of v.annual||[])yearLine([pct(v.share),y.first,y.last,pct(y.selected),v.equal.reason||pct(y.equal),spy.reason||pct(y.spy),Number.isFinite(y.equal)?((y.selected-y.equal)*100).toFixed(2):"—"]);
      }
      for(const [key,title,description] of [
       ["alternate","Alternate rebalance schedule","Switch from "+config.frequency+" to "+rows[0].alternate.frequency+" with the same rule and evaluation dates. Signals are recalculated at scheduled decisions."],
       ["delayed","One-session execution delay","Both portfolios start in cash at zero interest and trade one session later using the original signals. Existing holdings remain invested until each delayed trade."]]){
       const view=add("details","",sizing);add("summary",title,view);
       add("p",description+" Dollar amounts are per initial $10k. The change compares the selected account with its original timing.",view);
       const line=table(["Share","Entry","Fills","Selected end","Equal end","Selected change","Vs equal","Selected drawdown","Equal drawdown"],view);
       for(const v of rows){
        const s=v[key];
        line(s.reason?[pct(v.share),s.reason]:[pct(v.share),s.first,s.fills,cash(s.nav),cash(s.equal),v.net.reason||cash(s.nav-v.net.nav),cash(s.nav-s.equal),pct(-s.drawdown),pct(-s.equalDrawdown)]);
       }
      }
      const capture=add("details","",sizing);add("summary","Monthly upside and downside capture",capture);
      add("p","Sum of portfolio returns divided by the sum of SPY returns within positive or negative SPY months. Entry fees are included. Flat SPY months are excluded. Negative downside capture means a gain in down months on average.",capture);
      const line=table(["Share","Up months","Upside capture","Down months","Downside capture","Flat months omitted"],capture);
      for(const row of rows){
       const c=row.capture;
       line(c?[pct(row.share),c.up.n,pct(c.up.ratio),c.down.n,pct(c.down.ratio),c.flat]:[pct(row.share),row.net.reason||spy.reason]);
      }
      const stress=add("details","",sizing);add("summary","Sizing under higher costs",stress);
      add("p",(config.bp===100?"Already at the cost ceiling. ":"")+"Both accounts pay "+Math.min(100,config.bp+10)+" bp per side, capped at 100. Dollar differences are per initial $10k. The equal-weight allocation uses the same SPY funding.",stress);
      const fees=table(["Share","Vs equal at base cost","Vs equal at stress cost","Change in difference","Extra selected cost impact","Extra equal cost impact","Stressed drawdown"],stress);
      for(const row of rows){
       const s=row.stressed;
       fees(!s||s.reason?[pct(row.share),row.net.reason||s.reason]:[pct(row.share),cash(s.base),cash(s.edge),cash(s.delta),cash(s.cost),cash(s.passiveCost),pct(-s.drawdown)]);
      }
     }catch(e){if(id===generation)progress.textContent=e.message;}
    };
    const comparison=add("div","");
    function redraw(){
     comparison.replaceChildren();
     const toggle=add("button",pinned?"Clear pinned search":"Pin search for comparison",comparison);
     toggle.type="button";toggle.onclick=()=>{pinned=pinned?null:current;redraw();};
     if(!pinned)return;
     add("p","Pinned in this session · "+pinned.model+" · "+pinned.universe+" · "+pinned.frequency+" · "+pinned.fee_bp+" bp. Run or replay another search.",comparison);
     if(pinned.check===check)return;
     const differences=signalGuideDifferences(pinned,current);
     if(differences.length){
      add("p","Comparison withheld. Different "+differences.join(", ")+".",comparison);
      return;
     }
     add("p","Current minus pinned · "+((current.nav-pinned.nav)*10000).toFixed(2)+" dollars per $10k · "+((pinned.drawdown-current.drawdown)*100).toFixed(2)+" pp drawdown improvement.",comparison);
     const paired=table(["Search","Selected rule","Net CAGR","Drawdown","Volatility","Turnover","End per $10k"],comparison);
     for(const [name,v] of [["Pinned",pinned],["Current",current]])paired([name,v.model,pct(v.cagr),pct(-v.drawdown),pct(v.volatility),pct(v.turnover),(v.nav*10000).toFixed(2)]);
    }
    redraw();
    const keep=add("button","Save search in browser");keep.type="button";
    keep.onclick=()=>{
     try{save(config,check);keep.textContent="Saved";keep.disabled=true;}
     catch{keep.textContent="Storage unavailable · retry";}
    };
   }
   const detail=add("details","");add("summary",config.fixed?"Fixed rule feasibility":"All training attempts",detail);
   add("p",(config.fixed?"One specified rule.":"Highest net CAGR wins, then lower drawdown, shorter lookback and fewer positions. Exact ties follow display order.")+" Reversal buys prior losers. Low downside deviation ranks by the annualized root mean square of negative returns, with gains counted as zero. Historical membership is retrospective.",detail);
   const training=table(["Rule","Net CAGR","Drawdown","Turnover"],detail);
   for(const v of r.rows)training([label(v.s),v.reason||pct(v.net?.cagr),pct(-v.net?.drawdown),pct(v.net?.turnover)]);
   status.textContent=(imported?.rows?"Comparison replay matched · "+imported.rows.length+" allocations · ":imported?"Allocation replay matched · ":expected?"Replay matched · ":"")+r.valid+" of "+r.rows.length+" training runs available · "+Math.round(performance.now()-start)+" ms."+(warm?" Reused session results.":"");
  }catch(e){if(id===generation){out.replaceChildren();chart(null);status.textContent=e.message;}}
  finally{if(id===generation)button.disabled=false;}
 };
 return clear;
};
