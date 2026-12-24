"use strict";
(() => {
  const stages = ["eligible","added","member","fundamental","has_roa","has_efficiency",
                  "exact_efficiency","base_efficiency","new_efficiency"];
  function check(ok) {
    if (!ok) throw Error("Use matching stock breadth files with complete monthly counts through December 2020.");
  }
  function parse(source) {
    const [header,...lines] = source.trim().split(/\r?\n/);
    const fields = header.split(",");
    const monthly = fields[0]==="signal";
    check(new Set(fields).size===fields.length && (monthly
      ? ["signal","fill","population",...stages]
      : ["start","stage","rows","listings","delisted"]).every(k=>fields.includes(k)));
    const rows = lines.map(line=>{
      const values=line.split(",");
      check(values.length===fields.length);
      const r=Object.fromEntries(fields.map((k,i)=>[k,values[i]]));
      for(const k of monthly?stages:["start","rows","listings","delisted"]){
        check(/^\d+(?:\.0+)?$/.test(r[k]) && Number.isSafeInteger(+r[k]));
        r[k]=+r[k];
      }
      return r;
    });
    check(rows.length);
    return {monthly,rows};
  }
  const validDate = d=>/^\d{4}-\d{2}-\d{2}$/.test(d)&&Number.isFinite(Date.parse(d))&&
    new Date(d).toISOString().slice(0,10)===d;
  const month = d=>Number(d.slice(0,4))*12+Number(d.slice(5,7))-1;

  function combine(files) {
    const source=files.find(t=>t.monthly), totals=files.find(t=>!t.monthly);
    check(source&&totals);
    const periods=new Map(), months=new Map();
    for(const r of source.rows){
      check(validDate(r.signal)&&validDate(r.fill)&&r.fill<="2020-12-31"&&month(r.signal)+1===month(r.fill));
      check(["active","delisted"].includes(r.population)&&r.member===r.eligible+r.added&&
            r.has_efficiency===r.base_efficiency+r.new_efficiency&&r.exact_efficiency<=r.has_efficiency&&
            r.has_efficiency<=r.member);
      const key=month(r.fill);
      if(!months.has(key))months.set(key,{signal:r.signal,fill:r.fill});
      const pair=months.get(key);
      check(!pair[r.population]&&pair.signal===r.signal&&pair.fill===r.fill);
      pair[r.population]=r;
    }
    for(const r of totals.rows){
      check(stages.includes(r.stage)&&r.delisted<=r.listings&&r.listings<=r.rows&&r.start>=2011&&r.start<=2020);
      if(!periods.has(r.start))periods.set(r.start,{});
      const group=periods.get(r.start);
      check(!group[r.stage]);
      group[r.stage]=r;
    }
    check(Math.min(...months.keys())===Math.min(...periods.keys())*12);
    for(const [year,group] of periods){
      const sums=Object.fromEntries(stages.map(k=>[k,0]));
      group.months=[];
      for(let i=year*12;i<2021*12;i++){
        const pair=months.get(i);
        check(pair?.active&&pair?.delisted);
        group.months.push(pair);
        for(const k of stages)sums[k]+=pair.active[k]+pair.delisted[k];
      }
      check(stages.every(k=>group[k]?.rows===sums[k]));
    }
    return periods;
  }

  globalThis.mountBreadth=root=>{
    root.innerHTML=`<h2>US stock coverage</h2>
      <label>Open both stock breadth CSVs<input type="file" multiple accept=".csv" id="breadthFiles"></label>
      <p id="breadthStatus" role="status">Select STOCK_BREADTH_MONTHLY.csv and STOCK_BREADTH_COVERAGE.csv together. Files stay in this tab.</p>
      <div hidden id="breadthView">
      <label>Fill period<select id="breadthPeriod"></select></label>
      <div class="grid">
      <label>Membership<select id="breadthMembership"><option value="eligible">Original</option><option value="added">Added only · experimental</option><option value="member">Expanded</option></select></label>
      <label>Financial statement evidence<select id="breadthEvidence"><option value="has_efficiency">All income / assets matches</option><option value="exact_efficiency">Corroborated · ticker and name</option></select></label>
      </div>
      <p>Each column has its own filter. Evidence covers the expanded universe. These reports do not show how many added listings also have corroborated evidence.</p>
      <p id="breadthSummary" class="callout"></p>
      <small>Added listings require identity and exit review. Delisted counts use retrospective labels. Each listing can appear in multiple months.</small>
      <div class="scroll" style="max-height:360px"><table><thead><tr><th>Signal</th><th>Fill</th><th>Membership</th><th>Of which delisted</th><th>Evidence</th><th>Of which delisted</th></tr></thead><tbody id="breadthRows"></tbody></table></div></div>`;
    // Separate Worker 3 breadth-v2 snapshot, never inferred from the v1 CSVs.
    // Rows contain alias, issuer_change, added, corroborated, listing-months and usable income/assets.
    const identityCounts=[[false, false, false, false, 6674, 6601], [false, false, false, true, 128854, 127624], [false, false, true, true, 11461, 11246], [false, true, false, false, 9, 0], [false, true, false, true, 131, 131], [true, false, false, false, 3398, 3386]];
    const panel=document.createElement("details");
    panel.innerHTML=`<summary>Issuer identity review · frozen 2011–2020 snapshot</summary>
      <p>Separate from imported monthly totals. Counts are listing-months. Aliases are experimental. A changed SEC identifier requires identity review.</p>
      <div class="grid"><label>Ticker alias<select id="aliasFilter"><option value="any">Include aliases</option><option value="yes">Aliases only</option><option value="no">Exclude aliases</option></select></label>
      <label>Issuer change<select id="issuerFilter"><option value="no">Exclude changes</option><option value="yes">Changes only</option><option value="any">All records</option></select></label></div>
      <p id="issuerCounts" role="status"></p></details>`;
    root.append(panel);
    const aliases=panel.querySelector("#aliasFilter"), changes=panel.querySelector("#issuerFilter");
    const matches=(mode,v)=>mode==="any"||(mode==="yes")===v;
    function showEvidence(){
      const subset=identityCounts.filter(([alias,change])=>matches(aliases.value,alias)&&matches(changes.value,change));
      const sum=i=>subset.reduce((n,r)=>n+r[i],0).toLocaleString("en-US");
      panel.querySelector("#issuerCounts").textContent=sum(4)+" linked listing-months · "+sum(5)+" with income / average assets";
    }
    aliases.onchange=changes.onchange=showEvidence;showEvidence();
    const el=k=>root.querySelector("#breadth"+k);
    const file=el("Files"),view=el("View"),status=el("Status"),period=el("Period"),
      membership=el("Membership"),evidence=el("Evidence"),body=el("Rows"),summary=el("Summary");
    const fmt=n=>n.toLocaleString("en-US");
    let revision=0;
    file.onchange=async()=>{
      const request=++revision,files=Array.from(file.files);
      file.value="";
      view.hidden=true;
      period.replaceChildren();body.replaceChildren();summary.textContent="";
      period.onchange=membership.onchange=evidence.onchange=null;
      status.textContent="Reading coverage…";
      try{
        check(files.length===2&&files.every(f=>f.size<2e6));
        const data=combine(await Promise.all(files.map(async f=>parse(await f.text()))));
        if(request!==revision)return;
        for(const year of [...data.keys()].sort())period.add(new Option(year+" – 2020",year));
        function render(){
          const group=data.get(+period.value), m=membership.value,e=evidence.value;
          const describe=g=>fmt(g.listings)+" distinct listings ("+fmt(g.delisted)+" delisted), "+fmt(g.rows)+" listing-months";
          summary.textContent="Membership · "+describe(group[m])+". Evidence · "+describe(group[e])+".";
          body.replaceChildren();
          for(const {signal,fill,active:a,delisted:d} of group.months){
            const row=body.insertRow();
            for(const v of [signal,fill,fmt(a[m]+d[m]),fmt(d[m]),fmt(a[e]+d[e]),fmt(d[e])])
              row.insertCell().textContent=v;
          }
          status.textContent=group.months.length+" monthly decisions reconciled to coverage totals.";
        }
        period.onchange=membership.onchange=evidence.onchange=render;
        render();view.hidden=false;
      }catch(e){if(request===revision)status.textContent=e.message;}
    };
  };
})();
