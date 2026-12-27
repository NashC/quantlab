"use strict";
globalThis.mountEndpoints = async function(root, request) {
  const body=root.querySelector("#endpointBody"), drawer=root.querySelector("details");
  function openPanel(){
    if(location.hash==="#endpoints"){
      drawer.open=true;
      root.scrollIntoView();
    }
  }
  window.addEventListener("hashchange",openPanel);
  openPanel();
  const el=(parent,tag,value,css)=>{
    const child=document.createElement(tag);
    if(value!==undefined)child.textContent=value;
    if(css)child.className=css;
    parent.append(child);
    return child;
  };
  const percent=n=>(n*100).toFixed(2)+"%";
  let data;
  try {data=await request({action:"endpoint_grid"});}
  catch(e){body.textContent=e.message;return;}
  body.replaceChildren();
  el(body,"p","Frozen annual comparisons · 25 markets · Local currency · 3 equal positions · Quarterly rebalance · 5 bp per side. Final holdings are marked without a sale.");
  el(body,"p","63-session momentum vs 63-session low volatility. Screening uses realized returns and cannot determine eligibility in advance. Results use quarter-end valuations. They cannot show daily losses inside missing periods.");
  const form=el(body,"div",undefined,"filters");
  function menu(parent,id,title,options){
    const label=el(parent,"label",title),select=el(label,"select");
    select.id="ep"+id;
    for(const [key,name] of options)select.add(new Option(name,key));
    return select;
  }
  const modes={endpoint:"Observed endpoints",regional:"Regional repairs",archive:"Archived dividends",strict:"Strict daily prices"};
  const scope=menu(form,"Scenario","Valuation",Object.entries(modes));
  const filters=["market","asset","currency","start"].map((field,i)=>{
    const options=[...new Set(data.comparisons.map(x=>String(x.plan[field])))].sort();
    const title=["Market","Asset","Quote currency","Year"][i];
    return [field,menu(form,title.split(" ")[0],title,[["","All"],...options.map(x=>[x,x])])];
  });
  const status=menu(form,"Status","Result",[["screened","Screened"],["review","Needs review"],["blocked","Blocked"],["","All results"]]);
  const reasons=[...new Set(data.comparisons.flatMap(row=>
    Object.values(row.scenarios).flatMap(pair=>pair.flatMap(a=>a.review))))].sort();
  const reason=menu(form,"Reason","Review flag",[["","All flags"],...reasons.map(x=>[x,x])]);
  reason.disabled=true;
  const reset=el(form,"button","Reset filters");
  reset.type="button";
  const counts=el(body,"p",undefined,"epCounts");
  const note=el(body,"p");
  const picker=menu(body,"Plan","Comparison",[]);
  const selection=el(body,"small");
  const result=el(body,"div");
  const info=el(body,"details");
  el(info,"summary","What the checks cover");
  el(info,"p","Screened means no automated flag on either account. It does not confer Gold status. Review triggers include splits, cash conflicts, unavailable action evidence, adjusted-return differences over 10 bp, moves of at least 20% daily or 50% quarterly, and annual gains of 100% or losses of 50%.");
  el(info,"p",(data.us_inventory?"US dividend and split receipts cover 7,098 listings. Three split-only comparisons passed arithmetic review. ":"The US has no full frozen action inventory for endpoint recovery. ")+"An unobserved daily move cannot be screened. These retrospective results use the archived universe and may include leveraged products.");
  function accounts(row){return row.scenarios[scope.value];}
  function state(row){
    const pair=accounts(row);
    return pair.some(x=>x.block)?"blocked":pair.some(x=>x.status==="review")?"review":"screened";
  }
  function table(parent,headers,rows){
    const t=el(el(parent,"div",undefined,"scroll"),"table");
    const h=el(el(t,"thead"),"tr");
    headers.forEach(x=>el(h,"th",x));
    const b=el(t,"tbody");
    for(const row of rows){
      const tr=el(b,"tr");
      row.forEach(x=>el(tr,"td",x));
    }
  }
  function render(){
    result.replaceChildren();
    if(!picker.value)return;
    const row=data.comparisons[Number(picker.value)],pair=accounts(row);
    const names=["Momentum","Low volatility"];
    const flagged=state(row)!=="screened";
    el(result,"h3",flagged?state(row)==="blocked"?"Comparison blocked":"Review required":"Passed automated checks");
    const comparison=el(result,"details");
    el(comparison,"summary","Compare eligibility across valuation methods");
    table(comparison,["Valuation",...names],Object.entries(modes).map(([key,title])=>
      [title,...row.scenarios[key].map(a=>a.block?"Blocked · "+a.block:
        a.review.length?"Needs review":"Screened")]));
    pair.forEach((a,i)=>{
      if(a.block)el(result,"p",names[i]+" · "+a.block+" · period beginning "+a.at,"alert");
      if(a.review.length)el(result,"p",names[i]+" · "+a.review.join(" · "),"alert");
      if(row.flags[i].length){
        const detail=el(result,"details");
        el(detail,"summary",names[i]+" · inspect flagged holdings");
        table(detail,["Listing ID","From","To","Flag"],row.flags[i].map(f=>[f.id,f.start,f.end,f.flags.join(", ")]));
      }
    });
    for(const split of row.resolved_splits||[]){
      el(result,"p","Split arithmetic checked · listing "+split.id+" · "+split.day+" · ratio "+split.ratio+". Original holdings and returns retained.");
    }
    if(state(row)==="blocked")return;
    const panel=flagged?el(result,"details"):result;
    if(flagged)el(panel,"summary","Inspect flagged results for diagnosis");
    table(panel,["Account","Net return","Quarter-end drawdown","Fees ÷ initial value","Annualized one-way turnover"],
      pair.map((a,i)=>[names[i],percent(a.nav-1),percent(a.quarter_end_drawdown),percent(a.fees),percent(a.turnover)]));
    el(panel,"small","Turnover excludes the initial purchase. Costs include it and are shown as a share of starting capital.");
    const recovered=pair.some(a=>a.path.some(q=>q.holdings.some(h=>h[1]==="endpoint")));
    if(scope.value==="endpoint")el(panel,"p",recovered?
      "This comparison uses endpoint reconstruction.":"Both accounts completed without endpoint reconstruction.");
    el(panel,"h3","Quarterly net returns");
    table(panel,["From","To",...names],pair[0].path.map((q,i)=>[q.start,q.end,...pair.map(a=>percent(a.path[i].net_return))]));
    const breakdown=el(panel,"details");
    el(breakdown,"summary","Inspect the holdings and valuation used each quarter");
    table(breakdown,["Account","Period start","Listing ID","Valuation","Holding return before costs"],
      pair.flatMap((account,i)=>account.path.flatMap(q=>q.holdings.map(([id,route,factor])=>
        [names[i],q.start,id,modes[route],percent(factor-1)]))));
    const routes=[...new Set(pair.flatMap(a=>a.path.flatMap(q=>q.holdings.map(h=>modes[h[1]]))))];
    el(panel,"p","Valuations used · "+routes.join(" · "));
  }
  function update(){
    const prior=picker.value;
    reason.disabled=status.value!=="review";
    if(reason.disabled)reason.value="";
    picker.replaceChildren();
    const filtered=data.comparisons.map((row,i)=>({row,i})).filter(({row})=>
      filters.every(([key,select])=>!select.value||String(row.plan[key])===select.value));
    const n=s=>filtered.filter(({row})=>state(row)===s).length;
    counts.textContent=filtered.length+" requests · "+n("screened")+" screened · "+n("review")+" need review · "+n("blocked")+" blocked";
    note.textContent={strict:"Every daily price must qualify.",archive:"Includes reconciled archive dividend returns.",regional:"Adds isolated Swiss and London return repairs.",endpoint:"Adds observed entry and exit prices when daily records are incomplete and no intervening action is recorded."}[scope.value];
    for(const {row,i} of filtered){
      if(status.value && status.value!==state(row))continue;
      if(reason.value && !accounts(row).some(a=>a.review.includes(reason.value)))continue;
      const p=row.plan;
      picker.add(new Option([p.market,p.asset,p.currency,p.start,state(row)].join(" · "),i));
    }
    if([...picker.options].some(o=>o.value===prior))picker.value=prior;
    picker.disabled=!picker.length;
    selection.textContent=picker.length+" matching comparisons · Flag counts can overlap.";
    render();
    if(!picker.length)el(result,"p","No matching comparison. Change the result filter or reset filters.");
  }
  form.onchange=event=>{
    // Changing valuation must not silently select a different comparison.
    if(event.target===scope && picker.value){
      const row=data.comparisons[Number(picker.value)];
      if(status.value && state(row)!==status.value)status.value="";
      if(!accounts(row).some(a=>a.review.includes(reason.value)))reason.value="";
    }
    update();
  };
  picker.onchange=render;
  reset.onclick=()=>{for(const menu of form.querySelectorAll("select"))menu.selectedIndex=0;update();};
  update();
};
