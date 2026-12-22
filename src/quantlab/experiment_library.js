"use strict";
(() => {
  const el = id => document.getElementById(id);
  const frame = document.querySelector("#replayed iframe");
  const picked = new Set();
  let rows = [], skipped = 0, ticket = 0;
  async function post(url, data) {
    const response = await fetch(url, {method:"POST", redirect:"error",
      headers:{"Content-Type":"application/json","X-QuantLab-Token":document.querySelector("meta[name=quantlab-token]").content},
      body:JSON.stringify(data)});
    if (!response.ok) throw new Error("Request failed");
    return response.json();
  }
  function add(parent, tag, text) {
    const child = document.createElement(tag);
    if (text !== undefined) child.textContent = text;
    parent.append(child);
    return child;
  }
  function pct(value) { return (Number(value)*100).toFixed(2)+"%"; }
  function settings(row) {
    return [row.symbols.join(", "),row.allocation.replaceAll("_"," "),row.frequency, row.defense==="volatility"?row.target_pct+"% volatility target":row.defense==="trend"?"Trend filter":"No overlay",row.cap_pct+"% cap",row.lookback+" sessions",row.fee_bp+" bp"].join(" · ");
  }
  function metrics(parent, row) {
    const box = add(parent,"div");
    box.className = "stats";
    for (const [label,value] of [["CAGR",pct(row.cagr)],["Max drawdown",pct(row.max_drawdown)],
      ["Reset CAGR",pct(row.control_cagr)],["Turnover",Number(row.turnover).toFixed(2)+"×"]]) {
      add(add(box,"p",label),"strong",value);
    }
  }
  function closeReplay() {
    ticket++;
    frame.hidden = el("replayed").hidden = true;
    frame.removeAttribute("srcdoc");
  }
  async function replay(row) {
    closeReplay();
    const current = ticket;
    el("replayed").hidden = false;
    el("replay-note").textContent = "Recalculating saved accounts…";
    el("replayed").scrollIntoView();
    try {
      const result = await post("/api/strategy",{action:"replay",sha256:row.result_id});
      if (current !== ticket) return;
      if (result.state !== "REPLAY_VERIFIED" || result.sha256 !== row.result_id ||
          typeof result.html !== "string" || !result.html) throw new Error();
      frame.srcdoc = result.html;
      frame.hidden = false;
      el("replay-note").textContent = "Verified replay · "+result.sha256;
    } catch {
      if (current === ticket) el("replay-note").textContent = "Replay failed. Check the original pinned data and receipt.";
    }
  }
  function scopeKey(row) {
    if (!row.scope) return row;
    return JSON.stringify([row.scope,row.frequency,row.start,row.through,row.fee_bp,row.cap_pct,[...row.symbols].sort()]);
  }
  const plot = el("plot");
  let active, group=[];
  function svg(tag,attrs,value) {
    const node=document.createElementNS("http://www.w3.org/2000/svg",tag);
    for(const [k,v] of Object.entries(attrs))node.setAttribute(k,v);
    if(value!==undefined)node.textContent=value;
    plot.append(node);
    return node;
  }
  function draw() {
    if(!active || !plot.clientWidth)return;
    const width=plot.clientWidth, height=260;
    plot.setAttribute("viewBox","0 0 "+width+" "+height);
    plot.replaceChildren();
    const controls=[
      {label:"Reset",x:Number(active.control_drawdown),y:Number(active.control_cagr)},
      {label:"Hold",x:Number(active.hold_drawdown),y:Number(active.hold_cagr)}
    ].filter(r=>Number.isFinite(r.x)&&Number.isFinite(r.y));
    const points=group.map(row=>({row,x:Number(row.max_drawdown),y:Number(row.cagr)}));
    const all=controls.concat(points);
    const xmax=all.reduce((v,p)=>Math.max(v,p.x),.01)*1.05;
    const ymin=all.reduce((v,p)=>Math.min(v,p.y),0);
    const ymax=all.reduce((v,p)=>Math.max(v,p.y),0);
    const range=ymax-ymin||.01;
    const x=v=>58+(width-86)*v/xmax;
    const y=v=>211-191*(v-ymin)/range;
    const tick=v=>Number((v*100).toPrecision(3))+"%";
    for(let i=0;i<=4;i++){
      const v=ymin+i*range/4;
      svg("line",{x1:58,x2:width-28,y1:y(v),y2:y(v),stroke:"var(--line)"});
      svg("text",{x:50,y:y(v)+4,"text-anchor":"end"},tick(v));
    }
    const ticks=width<460?2:4;
    for(let i=0;i<=ticks;i++){
      const v=xmax*i/ticks;
      svg("text",{x:x(v),y:230,"text-anchor":"middle"},tick(v));
    }
    svg("text",{x:(width+30)/2,y:254,"text-anchor":"middle"},"Maximum drawdown");
    points.forEach((p,i)=>{
      const node=svg("circle",{cx:x(p.x),cy:y(p.y),r:6,fill:"var(--a)",opacity:.72,cursor:"pointer"});
      node.onclick=()=>select(i);
      const title=document.createElementNS(node.namespaceURI,"title");
      title.textContent=p.row.label+" · "+pct(p.y)+" CAGR · "+pct(p.x)+" drawdown";
      node.append(title);
    });
    controls.forEach((p,i)=>{
      const cx=x(p.x),cy=y(p.y),r=i?4:6;
      svg("rect",{x:cx-r,y:cy-r,width:2*r,height:2*r,transform:"rotate("+(i?0:45)+" "+cx+" "+cy+")",
        fill:"none",stroke:i?"var(--focus)":"var(--b)","stroke-width":2,"pointer-events":"none"});
    });
    svg("circle",{cx:x(Number(active.max_drawdown)),cy:y(Number(active.cagr)),r:10,
      stroke:"var(--ink)","stroke-width":2,fill:"none","pointer-events":"none"});
    const info=el("inspect");
    info.replaceChildren();
    add(info,"strong",active.label+" · "+active.saved_utc.slice(0,10));
    add(info,"p",settings(active));
    add(info,"p",active.start+" – "+active.through+" · Input group "+active.scope.slice(0,8));
    for(const entry of [{label:"● Selected",x:active.max_drawdown,y:active.cagr},...controls]){
      const line=add(info,"p",(entry.label==="Reset"?"◇ ":entry.label==="Hold"?"□ ":"")+entry.label+" · "+pct(entry.y)+" CAGR · "+pct(entry.x)+" loss");
      line.className="key-"+(entry.label==="Reset"?"reset":entry.label==="Hold"?"hold":"strategy");
    }
  }
  function select(i){
    active=group[i];
    el("case").selectedIndex=i;
    draw();
  }
  function chart(found){
    const groups=new Map();
    for(const row of found){
      const key=scopeKey(row);
      if(!groups.has(key))groups.set(key,[]);
      groups.get(key).push(row);
    }
    const sets=Array.from(groups.values()).sort((a,b)=>b.length-a.length);
    el("risk").hidden=!sets.length;
    if(!sets.length){active=undefined;group=[];return;}
    const selector=el("scope");
    selector.replaceChildren();
    sets.forEach((list,i)=>{
      const r=list[0];
      selector.add(new Option((i+1)+" · "+list.length+" cases · "+r.start.slice(0,4)+"–"+r.through.slice(0,4)+" · "+r.symbols.join(", ")+" · "+r.fee_bp+" bp · "+r.frequency+" · "+r.cap_pct+"% cap · "+r.scope.slice(0,8),i));
    });
    function chooseGroup(i){
      group=sets[i];
      selector.selectedIndex=i;
      el("case").replaceChildren();
      group.forEach((row,j)=>el("case").add(new Option((j+1)+" · "+row.label+" · "+settings(row),j)));
      select(Math.max(0,group.indexOf(active)));
    }
    selector.onchange=()=>chooseGroup(selector.selectedIndex);
    chooseGroup(Math.max(0,sets.findIndex(list=>list.includes(active))));
  }
  el("case").onchange=()=>select(el("case").selectedIndex);
  el("inspect-card").onclick=()=>{if(active)document.getElementById("case-"+active.cardIndex).focus();};
  new ResizeObserver(draw).observe(plot);
  function compare() {
    el("compare").hidden = !picked.size;
    const area = el("comparison");
    area.replaceChildren();
    for (const row of picked) {
      const column = add(area,"div");
      add(column,"strong",row.label);
      add(column,"p",settings(row));
      add(column,"p",row.start+" – "+row.through);
      metrics(column,row);
      add(column,"p",row.result_id);
    }
    const [a,b] = picked;
    const hint = el("hint");
    if (!b) hint.textContent = "Select one more case to compare. Selection persists across filters.";
    else if (scopeKey(a)!==scopeKey(b)) {
      hint.textContent = "Different inputs, caps, classifications, dates, schedules, fees or universes. Differences are withheld.";
    } else {
      const delta = field => (100*(Number(a[field])-Number(b[field]))).toFixed(2);
      hint.textContent = "First minus second in percentage points · CAGR "+delta("cagr")+
        " · Maximum drawdown "+delta("max_drawdown")+". Positive drawdown means deeper losses. Check source and settings in each replay.";
    }
  }
  function render() {
    const query = el("query").value.trim().toLowerCase();
    const found = rows.filter(r => (!el("family").value || r.family === el("family").value) &&
      (!el("allocation").value || r.allocation === el("allocation").value) &&
      [r.label,settings(r),r.result_id,r.start,r.through].join(" ").toLowerCase().includes(query));
    el("matches-note").textContent = found.length+" of "+rows.length+" cases · "+skipped+" skipped · BIL reserve · Reset uses the same rebalance schedule";
    chart(found);
    const area = el("results");
    area.replaceChildren();
    for (const row of found) {
      const card = add(area,"section");
      card.id="case-"+row.cardIndex;
      card.tabIndex=-1;
      card.classList.toggle("chosen",picked.has(row));
      add(card,"p",row.family.toUpperCase()+" · Saved "+row.saved_utc.slice(0,10));
      add(card,"h2",row.label);
      add(card,"p",settings(row));
      add(card,"p",row.start+" – "+row.through);
      metrics(card,row);
      const details = add(card,"details");
      add(details,"summary","Result ID");
      add(details,"p",row.result_id);
      const actions = add(card,"div");
      actions.className = "actions";
      const choose = add(actions,"button",picked.has(row)?"Remove":"Compare");
      choose.disabled = picked.size === 2 && !picked.has(row);
      choose.onclick = () => {
        if (picked.has(row)) picked.delete(row);
        else picked.add(row);
        render();
        if (picked.size) el("compare").scrollIntoView();
      };
      add(actions,"button",row.family==="batch"?"Replay batch":"Replay").onclick = () => replay(row);
    }
    compare();
  }
  el("clear").onclick = () => { picked.clear(); render(); };
  el("close").onclick = closeReplay;
  post("/api/experiments",{}).then(data => {
    rows = data.rows.map((row,cardIndex)=>({...row,cardIndex}));
    skipped = data.skipped;
    for (const key of [...new Set(rows.map(row=>row.allocation))].sort()) {
      el("allocation").add(new Option(key.replaceAll("_"," "),key));
    }
    for (const id of ["family","query","allocation"]) el(id).oninput = render;
    render();
  }).catch(()=>{ el("matches-note").textContent = "Cannot read the experiment library. Check local storage."; });
})();
