"use strict";
(() => {
  const get = id => document.getElementById(id);
  const data = JSON.parse(get("values").textContent);
  function node(tag, value, cls) {
    const el = document.createElement(tag);
    if (value !== undefined) el.textContent = value;
    if (cls) el.className = cls;
    return el;
  }
  const pct = value => (100*value).toFixed(2) + "%";
  function refresh() {
    const cost = get("cost").value, accounts = data[cost];
    const a = accounts[get("model").value], b = accounts[get("base").value];
    document.querySelectorAll("[data-cost]").forEach(el => el.hidden = el.dataset.cost !== cost);
    const table = node("table");
    const head = table.createTHead().insertRow();
    for (const label of ["Measure",a.label,b.label]) head.append(node("th", label));
    const body = table.createTBody();
    function add(label, first, second) {
      const row = body.insertRow();
      row.append(node("th",label),node("td",first),node("td",second));
    }
    for (const [key,label] of [["wealth","Ending wealth"],["cagr","CAGR"],["loss","Drawdown"],["cost","Costs"]])
      add(label, a[key], b[key]);
    for (const i of [0,1]) for (const j of [1,2])
      add(a.years[i][0]+(j===1?" return":" loss"),pct(a.years[i][j]),pct(b.years[i][j]));
    get("comparison").replaceChildren(table);
    get("caption").textContent = a.label + " minus " + b.label + " in percentage points. Right of center means a higher return.";
    const bars = get("bars");
    bars.replaceChildren();
    const diffs = a.years.map((p,i) => (p[1]-b.years[i][1])*100).slice(2);
    const scale = Math.max(1,...diffs.map(Math.abs));
    diffs.forEach((diff,i) => {
      const row = node("div",undefined,"year"), track = node("div",undefined,"track");
      const bar = node("b"), width = 50*Math.abs(diff)/scale;
      bar.style.background = diff>=0 ? "var(--a)" : "var(--b)";
      bar.style.width = width+"%";
      bar.style.left = (diff>=0 ? 50 : 50-width)+"%";
      track.append(bar);
      const sign = diff>0 ? "+" : diff<0 ? "−" : "";
      const size = diff && Math.abs(diff)<0.005 ? "<0.01" : Math.abs(diff).toFixed(2);
      row.append(node("span",a.years[i+2][0]),track,node("span",sign+size+" pp"));
      bars.append(row);
    });
  }
  for (const id of ["cost","model","base"]) get(id).addEventListener("change",refresh);
  refresh();
})();
