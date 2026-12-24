"use strict";
globalThis.mountSignalBatch=function(root,context,open){
 root.innerHTML=`<details><summary>Parameter sweep and walk-forward tests</summary>
 <p>Keep the current signal, dates, universe, skip, buffer, schedule and pricing. Enter 2–12 combinations. Each window starts fresh and includes entry costs. All tests are exploratory and use retrospective membership.</p>
 <label>Lookbacks in sessions<input value="63,126,252" maxlength="80"></label>
 <label>Position counts<input value="5,10" maxlength="80"></label>
 <button type="button">Test grid</button><p role="status"></p><div></div></details>`;
 const [looks,sizes]=root.querySelectorAll("input"),button=root.querySelector("button");
 const status=root.querySelector("[role=status]"),out=root.querySelector("div");
 let generation=0;
 function clear(){generation++;out.replaceChildren();status.textContent="";button.disabled=false;}
 looks.oninput=sizes.oninput=clear;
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
   const grid=signalGrid(r.settings,looks.value,sizes.value),m=pack.menus[r.menu],p=pack.panels[m.period],runs=[];
   for(const s of grid){
    status.textContent="Testing "+(runs.length+1)+" of "+grid.length;
    await pause();runs.push(signalTrial(p,m,s,r.valuation,r.bp,true));
   }
   status.textContent="Checking successive training windows…";
   const folds=await signalForward(p,m,grid,r.valuation,r.bp,pause);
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
