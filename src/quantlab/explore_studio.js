"use strict";
(() => {
  const $ = id => document.getElementById(id);
  const sides = ["benchmark", "portfolio"];
  const catalog = new Map();
  let checkpoint, busy = false, automaticName = true;
  const example = {
    name: "QQQ and BIL · Quarterly rebalance", start: "2015-12-31", through: "2025-12-31",
    starting_cash_usd: "10000", fee_bp: "5",
    benchmark: {frequency: "buy_and_hold", weights: {QQQ:"80", BIL:"20"}},
    portfolio: {frequency: "quarterly", weights: {QQQ:"80", BIL:"20"}}
  };
  for (const side of sides) {
    for (const [value,label] of Object.entries({
      buy_and_hold:"Buy and hold", monthly:"Monthly", quarterly:"Quarterly", annual:"Annual"
    })) $(side).add(new Option(label, value));
  }
  async function api(endpoint, payload) {
    const headers = {"Content-Type":"application/json",
      "X-QuantLab-Token":document.querySelector('meta[name="quantlab-token"]').content};
    if (["coverage","eligibility","run","batch-preview","batch-run"].includes(endpoint)) headers["X-QuantLab-Catalog"] = checkpoint;
    const response = await fetch("/api/" + endpoint, {
      method:"POST", headers, body: JSON.stringify(payload), redirect:"error", cache:"no-store"
    });
    const result = await response.json();
    if (!response.ok || result.error) {
      resetScreen();
      throw new Error(result.error || "The comparison could not be loaded.");
    }
    return result;
  }
  function message(text, error = false) {
    $("status").textContent = text;
    $("status").classList.toggle("invalid", error);
  }
  function clearResult() {
    $("report").hidden = $("download").hidden = true;
    $("report").removeAttribute("srcdoc");
    if ($("download").hasAttribute("href")) URL.revokeObjectURL($("download").href);
    $("download").removeAttribute("href");
    message("");
  }
  function controls() {
    $("fields").disabled = busy || !catalog.size;
    $("saved").disabled = busy || !$("saved").value;
    $("open").disabled = $("saved").disabled;
    $("batches").disabled = $("batch-open").disabled = busy || !$("batches").value;
    $("batch-fields").disabled = $("question").disabled = $("fields").disabled;
    $("batch-preview").disabled = $("batch-run").disabled = variants.length < 2 || editing !== null;
    $("batch-add").disabled = variants.length === 12 && editing === null;
    $("batch-add").textContent = editing === null ? "Add current variant" : "Update variant "+(editing+1);
    $("batch-cancel").hidden = editing === null;
  }
  function remember(item) {
    const label = item.name + " · " + item.start + " – " + item.through +
      (item.state === "BLOCKED" ? " · Blocked" : "") + " · " + item.id.slice(0,8);
    $("saved").add(new Option(label,item.id));
  }
  function rows() { return Array.from($("weights").rows); }
  function dateSpan(item) {
    if (!item) return "Outside current selection";
    if (item.screen==="PARTIAL") return "Incomplete price or action history";
    if (!item.first_close) return "No positive closes";
    return item.first_close+" – "+item.last_close;
  }
  let screening, limit = 12;
  const shortlist = new Set();
  function renderPicks() {
    const codes = [...shortlist].sort();
    $("universe-count").textContent = codes.length+" of 11 selected"+
      (codes.length===11 ? " · Remove a fund to choose another." : "");
    $("universe-open").hidden = codes.length<2;
    if (codes.length>=2) $("universe-open").href = "/rotation#funds="+codes.join(",");
    else $("universe-open").removeAttribute("href");
    $("universe-clear").hidden = !codes.length;
    $("universe-picks").replaceChildren();
    for (const code of codes) {
      const chip = document.createElement("button");
      chip.type = "button";
      chip.textContent = code+" ×";
      chip.setAttribute("aria-label","Remove "+code+" from shortlist");
      chip.onclick = ()=>{
        shortlist.delete(code);
        screenList();
        ($("universe-picks").firstElementChild || $("screen-query")).focus();
      };
      $("universe-picks").append(chip);
    }
  }
  $("universe-clear").onclick = ()=>{
    shortlist.clear();
    screenList();
    $("screen-query").focus();
  };
  function currentWindow() {
    return [$("start").value,$("through").value,checkpoint].join("|");
  }
  function resetScreen() {
    screening = null;
    shortlist.clear();
    renderPicks();
    $("screen-results").hidden = true;
    $("screen-list").replaceChildren();
    $("screen-status").textContent = "";
  }
  function screenList() {
    if (!screening) return;
    const used = new Set(rows().map(row=>row.dataset.symbol));
    const [venue,currency,mode] = ["venue","currency","mode"].map(k=>$("screen-"+k).value);
    const query = $("screen-query").value.trim().toUpperCase();
    renderPicks();
    const reason = $("screen-reason").value;
    const matches = screening.instruments.filter(item=>
      (!reason || item.reasons.includes(reason)) &&
      (!venue || (item.venue || "Unknown")===venue) &&
      (!currency || (item.currency || "Unknown")===currency) &&
      (!mode || (item.reasons.length ? "fail":"pass")===mode) &&
      (item.code+" "+(catalog.get(item.code)?.name || "")).toUpperCase().includes(query));
    $("screen-list").replaceChildren();
    $("screen-count").textContent = "Showing "+Math.min(limit,matches.length)+" of "+matches.length+" matches";
    $("screen-more").hidden = matches.length<=limit;
    for (const item of matches.slice(0,limit)) {
      const li = document.createElement("li"), description = document.createElement("div");
      const info = document.createElement("span"), add = document.createElement("button");
      description.textContent = [item.code,catalog.get(item.code)?.name].filter(Boolean).join(" · ");
      info.textContent = [item.venue,item.currency,item.reasons.length ?
        "Excluded · "+item.reasons.join(", ").replaceAll("_"," ") : "Candidate"].filter(Boolean).join(" · ");
      description.append(info);
      const span = document.createElement("span");
      span.textContent = dateSpan(catalog.get(item.code));
      description.append(span);
      strategyLink(description,item.code);
      add.type = "button";
      add.textContent = used.has(item.code) ? "Added" : item.reasons.length ? "Add for review" : "Add";
      add.disabled = used.has(item.code) || used.size>=12 || !catalog.has(item.code);
      add.setAttribute("aria-label",add.textContent+" screened "+item.code);
      add.onclick = ()=>{
        clearResult();
        const row = addFund(item.code,["0","0"]);
        allocations();
        suggestName();
        row.querySelector("input").select();
      };
      const actions = document.createElement("div");
      actions.className = "screen-actions";
      actions.append(add);
      if (!item.reasons.length && catalog.has(item.code) && item.code!=="BIL" &&
          /^[A-Z][A-Z0-9]{0,9}$/.test(item.code)) {
        const pick = document.createElement("button");
        pick.type = "button";
        pick.dataset.code = item.code;
        const selected = shortlist.has(item.code);
        pick.textContent = selected ? "Selected" : "Shortlist";
        pick.setAttribute("aria-label","Shortlist "+item.code);
        pick.setAttribute("aria-pressed",String(selected));
        pick.disabled = !selected && shortlist.size>=11;
        pick.onclick = ()=>{
          if (selected) shortlist.delete(item.code);
          else shortlist.add(item.code);
          screenList();
          $("screen-list").querySelector('button[data-code="'+item.code+'"]').focus({preventScroll:true});
        };
        actions.append(pick);
      }
      li.append(description,actions);
      $("screen-list").append(li);
    }
  }
  $("screen-more").onclick = ()=>{ limit+=12; screenList(); };
  $("screen-results").oninput = e=>{
    if (e.target===$("screen-reason") && e.target.value) $("screen-mode").value="fail";
    if (e.target===$("screen-mode") && e.target.value!=="fail") $("screen-reason").value="";
    limit=12;
    screenList();
  };
  $("screen-query").onkeydown = e=>{ if(e.key==="Enter") e.preventDefault(); };
  $("coverage").onclick = async ()=>{
    if (busy) return;
    clearResult();
    resetScreen();
    const start = $("start").value, through = $("through").value, key = currentWindow();
    if (!start || !through || start>=through) {
      $("screen-status").textContent = "Choose a start date before the end date.";
      return;
    }
    busy = true;
    controls();
    $("screen-status").textContent = "Checking the selected dates…";
    try {
      const result = await api("coverage",{start,through});
      if (key!==currentWindow()) return resetScreen();
      screening = {...result,key};
      $("screen-status").textContent = start+" – "+through+" · "+result.candidates+" candidates among "+result.examined+" ETFs";
      for (const field of ["venue","currency"]) {
        const select = $("screen-"+field);
        select.replaceChildren(new Option("All",""));
        for (const value of [...new Set(result.instruments.map(i=>i[field] || "Unknown"))].sort())
          select.add(new Option(value,value));
      }
      const reasons = $("screen-reason");
      reasons.replaceChildren(new Option("All reasons",""));
      for (const [key,count] of Object.entries(result.exclusion_counts).sort((a,b)=>b[1]-a[1]))
        reasons.add(new Option(key.replaceAll("_"," ")+" ("+count+")",key));
      limit = 12;
      $("screen-mode").value = $("screen-query").value = "";
      $("screen-results").hidden = false;
      screenList();
    } catch(error) {
      $("screen-status").textContent = error.message;
    } finally { busy=false; controls(); }
  };
  function updateRange() {
    if (screening && screening.key!==currentWindow()) resetScreen();
    if (screening) screenList();
    const symbols = rows().map(row=>row.dataset.symbol);
    $("range").parentElement.hidden = !symbols.length || !catalog.size;
    $("use-range").hidden = true;
    if (!symbols.length || !catalog.size) return;
    const items = symbols.map(code=>catalog.get(code));
    const missing = symbols.filter((_,i)=>!items[i]?.first_close || items[i].screen==="PARTIAL");
    let note = "The date range can include gaps. Each run checks prices and corporate actions.";
    if (missing.length) {
      $("range").textContent = "Incomplete current inputs for "+missing.join(", ");
      note = "Choose other funds or check again after an archive update.";
    } else {
      const first = items.map(item=>item.first_close).sort().at(-1);
      const last = items.map(item=>item.last_close).sort()[0];
      if (first >= last) {
        $("range").textContent = "Fewer than two overlapping price dates";
        note = "Choose funds with overlapping histories.";
      } else {
        $("range").textContent = "Current price range · "+first+" – "+last;
        $("use-range").hidden = first===$("start").value && last===$("through").value;
        $("use-range").onclick = () => {
          clearResult();
          $("start").value = first;
          $("through").value = last;
          updateRange();
        };
        const outside = items.filter(item=>item.first_close>$("start").value || item.last_close<$("through").value);
        if (outside.length) note = "Selected dates exceed the price history for "+outside.map(item=>item.code).join(", ")+".";
      }
    }
    $("range-note").textContent = note;
  }
  function proposedTitle() {
    const codes = rows().map(row=>row.dataset.symbol).sort();
    const label = codes.join(" / ");
    const title = label.length>60 ? codes.length+" ETFs" : label;
    return title ? title+" · "+$("portfolio").selectedOptions[0].textContent : "";
  }
  function suggestName() {
    if (automaticName) $("name").value = proposedTitle();
  }
  function allocations() {
    const basket = rows().map(r=>r.dataset.symbol).filter(s=>s!=="BIL").sort();
    const eligible = basket.length>=2 && basket.length<=11 && basket.every(s=>/^[A-Z][A-Z0-9]{0,9}$/.test(s));
    $("rotation-link").href = eligible ? "/rotation#funds="+basket.join(",") : "/rotation";
    $("rotation-link").textContent = eligible ? "Compare rotation for "+basket.length+" funds" : "Compare ETF rotation";
    const result = {};
    for (const [index,side] of sides.entries()) {
      let total = 0;
      const entries = [];
      for (const row of rows()) {
        const value = row.querySelectorAll("input")[index].value.trim();
        if (!/^(?:\d{1,3}|\d{0,3}\.\d{1,8})$/.test(value) || Number(value)>100) {
          total = NaN;
          continue;
        }
        // Scale each term before summing so fractional percentage totals are exact.
        const units = Math.round(Number(value)*1e8);
        total += units;
        if (units) entries.push([row.dataset.symbol, (units/1e8).toFixed(8).replace(/\.?0+$/, "")]);
      }
      const cell = $(side+"-total");
      cell.textContent = Number.isFinite(total) ? (total/1e8).toLocaleString("en-US",{maximumFractionDigits:8})+"%" : "Invalid";
      cell.classList.toggle("invalid",total!==1e10);
      if (total===1e10) result[side] = {weights:Object.fromEntries(entries), frequency:$(side).value};
    }
    $("count").textContent = rows().length + " of 12";
    updateRange();
    return result;
  }
  function addFund(code, values, recordedName) {
    const row = $("weights").insertRow();
    row.dataset.symbol = code;
    const heading = document.createElement("th");
    heading.scope = "row";
    heading.textContent = code;
    const fund = document.createElement("span");
    fund.className = "fund";
    const item = catalog.get(code);
    fund.textContent = recordedName || item?.name || "Saved ETF";
    if (recordedName && item?.name && recordedName!==item.name) {
      fund.textContent += " · Current listing: "+item.name;
    }
    fund.title = fund.textContent;
    heading.append(fund);
    strategyLink(heading,code);
    row.append(heading);
    for (const [index,side] of sides.entries()) {
      const input = document.createElement("input");
      input.setAttribute("aria-label",code + " " + side + " weight (%)");
      input.inputMode = "decimal";
      input.maxLength = 12;
      input.value = values[index];
      input.required = true;
      const cell = row.insertCell();
      cell.className = "weight";
      cell.append(input);
    }
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "remove";
    remove.textContent = "×";
    remove.setAttribute("aria-label","Remove "+code);
    remove.addEventListener("click",()=>{
      row.remove(); clearResult(); allocations(); suggestName(); $("search").focus();
    });
    row.insertCell().append(remove);
    return row;
  }
  function fill(data, listings) {
    for (const key of ["name","start","through"]) $(key).value = data[key];
    $("capital").value = data.starting_cash_usd;
    $("fee").value = data.fee_bp;
    $("search").value = "";
    $("matches").hidden = true;
    $("weights").replaceChildren();
    const codes = new Set();
    for (const side of sides) {
      $(side).value = data[side].frequency;
      Object.keys(data[side].weights).forEach(code=>codes.add(code));
    }
    for (const code of codes) addFund(code, sides.map(side=>data[side].weights[code] ?? "0"), listings?.[code]);
    automaticName = !listings || data.name===example.name || data.name===proposedTitle();
    allocations();
  }
  function strategyLink(parent, code) {
    if (!catalog.has(code) || code === "BIL" || !/^[A-Z][A-Z0-9]{0,9}$/.test(code)) return;
    const link = document.createElement("a");
    link.href = "/strategy-builder#symbol="+code;
    link.target = "_blank";
    link.rel = "noopener";
    link.className = "strategy-link";
    link.textContent = "Test strategy";
    link.setAttribute("aria-label","Test strategy for "+code+" in a new tab");
    parent.append(link);
  }
  const finder = document.querySelector(".finder");
  function find() {
    const query = $("search").value.trim().toUpperCase();
    const matches = $("matches");
    matches.replaceChildren();
    matches.hidden = !query;
    if (!query) return;
    const used = new Set(rows().map(row=>row.dataset.symbol));
    const found = [];
    if (used.size<12) {
      for (const item of catalog.values()) {
        if (used.has(item.code)) continue;
        const rank = item.code === query ? 0 : item.code.startsWith(query) ? 1 :
          (item.code+" "+item.name).toUpperCase().includes(query) ? 2 : 3;
        if (rank<3) found.push({item,rank});
      }
    }
    if (!found.length) {
      const note = document.createElement("p");
      note.textContent = used.size>=12 ? "Remove a fund to add another." :
        used.has(query) ? "Already included." : "No available match in this archive.";
      matches.append(note);
    }
    for (const {item} of found.sort((a,b)=>a.rank-b.rank).slice(0,12)) {
      const button = document.createElement("button");
      button.type = "button";
      button.setAttribute("aria-label","Add "+item.code);
      const code = document.createElement("strong"), detail = document.createElement("span");
      code.textContent = item.code;
      detail.textContent = [item.name,item.venue,dateSpan(item)].filter(Boolean).join(" · ");
      button.append(code,detail);
      button.addEventListener("click",()=>{
        clearResult();
        const row = addFund(item.code,["0","0"]);
        allocations();
        suggestName();
        $("search").value = "";
        matches.hidden = true;
        row.querySelector("input").select();
      });
      const result = document.createElement("div");
      result.append(button);
      strategyLink(result,item.code);
      matches.append(result);
    }
  }
  $("search").addEventListener("input",find);
  $("search").addEventListener("focus",find);
  finder.addEventListener("keydown",e=>{
    if (e.key==="Escape") {
      e.preventDefault();
      $("search").focus();
      $("matches").hidden = true;
    } else if (e.key==="Enter" && e.target===$("search")) {
      e.preventDefault();
      if (!$("matches").hidden) $("matches").querySelector("button")?.click();
    } else if (["ArrowUp","ArrowDown"].includes(e.key)) {
      e.preventDefault();
      if ($("matches").hidden) find();
      const choices = [$("search"),...$("matches").querySelectorAll("button,a")];
      const i = choices.indexOf(e.target);
      choices[(i+(e.key==="ArrowDown"?1:choices.length-1))%choices.length].focus();
    }
  });
  for (const event of ["focusin","pointerdown"]) document.addEventListener(event,e=>{
    if (!finder.contains(e.target)) $("matches").hidden = true;
  });
  $("name").addEventListener("input", e=>{
    automaticName = false;
    const name = e.target;
    if (name.value.includes("\n")) name.value = name.value.replace(/[\r\n]+/g," ");
  });
  $("builder").addEventListener("input",e=>{
    if (e.target!==$("search") && !e.target.closest("#screen-results")) {
      clearResult();
      allocations();
      if (sides.includes(e.target.id) || e.target.closest("#weights")) suggestName();
    }
  });
  window.addEventListener("message",e=>{
    const frame = $("report");
    if (e.source === frame.contentWindow && e.origin==="null" && e.data?.type==="quantlab-height" &&
        Number.isFinite(e.data.height)) frame.height = Math.min(20000, Math.max(300,Math.ceil(e.data.height)+2));
  });
  async function compare(endpoint,payload) {
    if (busy) return;
    busy = true;
    clearResult();
    controls();
    message(endpoint==="run" ? "Checking coverage and running the comparison…" : "Verifying the saved inputs and replaying both portfolios…");
    try {
      const result = await api(endpoint,payload);
      if (endpoint==="open") { editing = null; drawBatch(); fill(result.variant, result.listings); }
      if (!$("saved").value) $("saved").replaceChildren();
      if (![...$("saved").options].some(option=>option.value===result.id)) remember(result);
      $("saved").value = result.id;
      $("download").href = URL.createObjectURL(new Blob([result.html],{type:"text/html"}));
      $("download").download = "quantlab-"+result.id.slice(0,12)+".html";
      $("download").hidden = false;
      $("report").hidden = false;
      $("report").srcdoc = result.html;
      const blocked = result.state==="BLOCKED";
      const status = blocked ? "Blocked · Review the data gaps below." :
        endpoint==="run" ? "Comparison saved" : "Saved comparison verified";
      message(status + " · "+result.checkpoint.toLocaleString("en-US")+" responses at capture", blocked);
    } catch(error) {
      message(error.message,true);
    } finally {
      busy = false;
      controls();
      $("status").focus({preventScroll:true});
      $("status").scrollIntoView({block:"start"});
    }
  }
  $("saved").addEventListener("change",()=>{
    clearResult();
    message("Reopen to load the selected comparison and verify its original inputs.");
  });
  $("open").addEventListener("click",()=>compare("open",{id:$("saved").value}));
  function currentVariant() {
    clearResult();
    const config = allocations();
    const start = $("start").value, through = $("through").value;
    const name = $("name").value.trim();
    if (!name) return message("Enter a variant name.",true);
    if (start>=through) return message("Choose a start date before the end date.",true);
    if (!config.benchmark || !config.portfolio)
      return message("Use weights from 0 to 100 with up to eight decimal places. Both columns must total 100%.",true);
    if (rows().some(row=>sides.every(side=>!Object.hasOwn(config[side].weights,row.dataset.symbol))))
      return message("Remove any ETF with zero weight in both columns or give it a positive weight.",true);
    return {...config,name,start,through,starting_cash_usd:$("capital").value.trim(),fee_bp:$("fee").value.trim()};
  }
  $("builder").addEventListener("submit", e=>{
    e.preventDefault();
    if (busy || !catalog.size) return;
    const variant = currentVariant();
    if (variant) compare("run",variant);
  });

  $("eligibility").onclick = async ()=>{
    if (busy || !$("builder").reportValidity()) return;
    const variant = currentVariant();
    if (!variant) return;
    busy=true;
    controls();
    message("Checking portfolio eligibility…");
    try {
      const result = await api("eligibility",variant);
      $("report").srcdoc = result.html;
      $("report").hidden = false;
      message(result.state==="READY" ? "Ready for exploratory backtesting" :
        "Blocked · Check prices and events below.",result.state!=="READY");
    } catch(error) { message(error.message,true); }
    finally {
      busy=false; controls();
      $("status").focus({preventScroll:true});
      $("status").scrollIntoView({block:"start"});
    }
  };
  let variants = [], editing = null;
  function rememberBatch(item) {
    const saved = $("batches");
    if (!saved.value) saved.replaceChildren();
    if (![...saved.options].some(opt=>opt.value===item.id))
      saved.add(new Option(item.question+" · "+item.id.slice(0,8),item.id));
  }
  function drawBatch() {
    $("batch-count").textContent = variants.length+(variants.length===1 ? " variant" : " variants");
    $("variants").replaceChildren();
    variants.forEach((v,i)=>{
      const li = document.createElement("li"), title = document.createElement("div");
      title.textContent = (i+1)+". "+v.name;
      const summary = document.createElement("p");
      const weights = Object.entries(v.portfolio.weights).map(([k,w])=>k+" "+w+"%").join(", ");
      summary.textContent = weights+" · "+v.portfolio.frequency.replaceAll("_"," ")+" · "+v.fee_bp+" bp";
      title.append(summary);
      li.append(title);
      for (const label of ["Edit","Remove"]) {
        const button = document.createElement("button");
        button.textContent = label;
        button.setAttribute("aria-label",label+" variant "+(i+1));
        button.disabled = editing !== null;
        button.onclick = ()=>{
          clearResult();
          if (label==="Edit") {
            editing = i;
            fill(v,{});
            $("name").focus();
          } else variants.splice(i,1);
          drawBatch();
        };
        li.append(button);
      }
      $("variants").append(li);
    });
    controls();
  }
  $("batch-add").onclick = ()=>{
    if (!$("builder").reportValidity()) return;
    const v = currentVariant();
    if (!v) return;
    if (variants.some((other,i)=>i!==editing && other.name===v.name))
      return message("Give each variant a different name.", true);
    variants[editing ?? variants.length] = v;
    editing = null;
    drawBatch();
  };
  $("batch-cancel").onclick = ()=>{
    fill(variants[editing],{});
    editing = null;
    clearResult();
    drawBatch();
  };
  $("question").oninput = $("batches").onchange = clearResult;
  async function batch(endpoint) {
    if (busy) return;
    clearResult();
    const opening = endpoint==="batch-open", question = $("question").value.trim().replace(/[\r\n]+/g," ");
    if (!opening && !question) {
      $("question").focus();
      return message("Enter a research question for the batch.",true);
    }
    busy = true;
    controls();
    message(opening ? "Verifying saved batch…" : endpoint==="batch-run" ? "Running batch…" : "Checking inputs…");
    try {
      const result = await api(endpoint,opening ? {id:$("batches").value} : {schema:1,question,variants});
      if (opening) {
        variants = result.plan.variants;
        editing = null;
        $("question").value = result.plan.question;
        fill(variants[0],{});
        drawBatch();
      }
      if (result.id) {
        rememberBatch({id:result.id,question:result.plan.question});
        $("batches").value = result.id;
        $("download").href = URL.createObjectURL(new Blob([result.html],{type:"text/html"}));
        $("download").download = "quantlab-batch-"+result.id.slice(0,12)+".html";
        $("download").hidden = false;
      }
      $("report").srcdoc = result.html;
      $("report").hidden = false;
      const blocked = result.state==="BLOCKED";
      const title = opening ? "Saved batch verified" : result.id ? "Batch saved" : "Coverage preview";
      message(title+(blocked ? " · Blocked. Review the gaps below." : ""),blocked);
    } catch(error) {
      message(error.message,true);
    } finally {
      busy = false;
      controls();
      $("status").focus({preventScroll:true});
      $("status").scrollIntoView({block:"start"});
    }
  }
  for (const id of ["batch-preview","batch-run","batch-open"]) $(id).onclick = ()=>batch(id);
  async function init() {
    try {
      const data = await api("catalog",{});
      checkpoint = data.catalog_id;
      for (const item of data.instruments) catalog.set(item.code,item);
      $("source").textContent = [data.source, data.vintage, data.responses != null ?
        data.responses.toLocaleString("en-US")+" responses" : "", catalog.size.toLocaleString("en-US")+" ETFs"].filter(Boolean).join(" · ");
      if (data.warning || !catalog.size) {
        $("warning").textContent = data.warning || "Archive unavailable. Reopen a saved comparison to verify it.";
        $("warning").hidden = false;
      }
      $("saved").replaceChildren();
      data.saved.forEach(remember);
      (data.batches || []).forEach(rememberBatch);
      if (!data.saved.length) $("saved").add(new Option("No saved comparisons",""));
      const available = catalog.has("QQQ") && catalog.has("BIL");
      fill(available ? example : {...example,name:"",benchmark:{...example.benchmark,weights:{}},portfolio:{...example.portfolio,weights:{}}});
      controls();
    } catch (error) {
      $("source").textContent = "Archive unavailable";
      message(error.message,true);
    }
  }
  init();
})();
