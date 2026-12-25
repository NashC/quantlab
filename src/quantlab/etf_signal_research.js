"use strict";
globalThis.mountSignalResearch=function(root,context,openRun){
 root.innerHTML='<details><summary>Compare rules and validate across time</summary><p>Run momentum and low volatility on the same dated universe. Full-period results are exploratory. Annual tests select only from prior training results. Separate sector comparisons use the nine original sectors.</p><button type="button">Run comparisons</button><p role="status"></p><div></div></details>';
 const button=root.querySelector("button"),out=root.querySelector("div"),status=root.querySelector("[role=status]");
 let version=0;
 function clear(){version++;out.replaceChildren();status.textContent="";button.disabled=false;}
 function add(tag,value,parent=out){
  const node=document.createElement(tag);node.textContent=value;parent.append(node);return node;
 }
 function table(headers){
  const wrap=add("div","");wrap.className="scroll";
  const t=add("table","",wrap),head=t.createTHead().insertRow(),body=t.createTBody();
  headers.forEach(h=>add("th",h,head));
  return values=>{
   const tr=body.insertRow();
   values.forEach(v=>tr.insertCell().textContent=v);
   return tr;
  };
 }
 const pct=x=>Number.isFinite(x)?(100*x).toFixed(2)+"%":"—";
 const pp=x=>Number.isFinite(x)?(100*x).toFixed(2):"—";
 const label=s=>s?(s.rule==="momentum"?"Momentum":"Low volatility")+" · "+s.lookback:"—";
 const edge=(r,b)=>b?.reason||pp(r?.cagr-b?.cagr);
 button.onclick=async()=>{
  clear();
  const id=version,{pack,current:run}=context();
  if(!run){status.textContent="Recalculate the signal first.";return;}
  button.disabled=true;
  const pause=async()=>{await new Promise(resolve=>setTimeout(resolve,0));if(id!==version)throw Error("Cancelled");};
  try{
   const base=pack.menus[run.menu],panel=pack.panels[base.period],menu=signalSubset(base,run.subset||"").menu;
   const s=run.settings;
   status.textContent="Comparing fixed rules and rolling training windows…";
   await pause();
   const rows=signalPaired(panel,menu,run);
   await pause();
   const {tests,summary,remainder}=await signalValidation(panel,menu,run,rows,pause);
   if(id!==version)return;
   const fees=signalFeeSweep(panel,menu,run),eras=signalEraPairs(pack,run);
   add("h4","Fixed rules");
   add("p",[signalScope(run),s.start+" – "+s.end,s.frequency,s.count+" positions","buffer "+s.buffer,"momentum skip "+s.skip,run.valuation,run.bp+" bp per side"].join(" · "));
   const fixed=table(["Rule · sessions","Net CAGR","Drawdown","vs equal (pp)","vs SPY (pp)","Inspect"]);
   for(const r of rows){
    const tr=fixed([label(r.settings),r.net.reason||pct(r.net.cagr),pct(-r.net.drawdown),edge(r.net,r.equal),edge(r.net,r.spy)]);
    const cell=tr.insertCell();
    if(!r.net.reason){
     const inspect=add("button","Open",cell);inspect.type="button";
     inspect.onclick=()=>openRun({menu:run.menu,subset:run.subset,bp:run.bp,valuation:run.valuation,settings:r.settings});
    }
   }
   add("h4","Walk-forward tests");
   add("p","Each test starts fresh after 24 months of training. Highest training net CAGR wins, with lower drawdown then shorter lookback breaking ties. Exact ties favor momentum. Each row covers 12 complete months and includes entry costs.");
   if(!tests.length)add("p","Choose at least 36 full months to obtain a test.");
   else{
    const annual=table(["Training dates","Test dates","Valid trials","Selected rule","Training CAGR","Training lead (pp)","Test CAGR","Drawdown","vs equal (pp)","vs SPY (pp)"]);
    for(const t of tests){
     const [net,equal,spy]=t.net||[];
     annual([t.train+" – "+t.cut,t.test+" – "+t.last,t.valid+" / "+rows.length,label(t.winner),pct(t.score),pp(t.margin),t.reason||net?.reason||pct(net?.cagr),pct(-net?.drawdown),edge(net,equal),edge(net,spy)]);
    }
    if(remainder)add("p",remainder+" trailing months omitted because the test year is incomplete.");
    for(const r of summary)add("p",r.name+" · "+r.wins+" wins, "+r.losses+" losses, "+r.ties+" ties, "+r.missing+" unmatched · median edge "+pp(r.median)+" pp");
   }
   add("h4","Trading costs for the active rule");
   add("p",label(s)+" · unchanged targets. Each benchmark pays the same rate on its own trades.");
   const sweep=table(["bp per side","Net CAGR","vs zero cost (pp)","Drawdown","Fees per $10k","vs equal (pp)","vs SPY (pp)"]);
   for(const f of fees)sweep([f.cost,f.reason||pct(f.cagr),pp(f.cagr-fees[0].cagr),pct(-f.drawdown),Number.isFinite(f.fees)?(f.fees*10000).toFixed(2):"—",f.equalReason||pp(f.equal),f.spyReason||pp(f.spy)]);
   add("h4","Separate sector history");
   add("p","Three of nine original sectors, no retention buffer. Same lookback, skip, schedule, pricing and costs. Two separate 105-month runs after warm-up. These runs do not extend the active ticker list.");
   const history=table(["Period","Rule · sessions","Net CAGR","Drawdown","vs equal (pp)","vs SPY (pp)"]);
   for(const e of eras){
    if(e.reason){history([e.key,e.reason]);continue;}
    for(const r of e.rows)history([e.start+" – "+e.end,label(r.settings),r.net.reason||pct(r.net.cagr),pct(-r.net.drawdown),edge(r.net,r.equal),edge(r.net,r.spy)]);
   }
   status.textContent=rows.length+" fixed rules · "+tests.length+" annual tests · "+fees.length+" fee levels. Save the active signal to repeat this comparison.";
  }catch(e){if(id===version){out.replaceChildren();status.textContent=e.message;}}
  finally{if(id===version)button.disabled=false;}
 };
 return clear;
};
