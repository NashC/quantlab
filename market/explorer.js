"use strict";
const $ = id => document.getElementById(id);
const funds = JSON.parse($("data").textContent);
const text = (id, value) => $(id).textContent = value;
function node(tag, value) {
  const item = document.createElement(tag);
  item.textContent = value ?? "—";
  return item;
}
function table(id, labels, rows) {
  const target = $(id);
  target.replaceChildren();
  const title = target.createTHead().insertRow();
  labels.forEach(label => title.append(node("th", label)));
  const body = target.createTBody();
  rows.forEach(values => {
    const row = body.insertRow();
    values.forEach(value => row.append(node("td", value || (value === 0 ? 0 : "—"))));
  });
}
let fund = funds.find(f => f.ticker === "SPY.US"), prices = [], gaps = [], offset = 0;
const columns = {
  prices:["Session","Raw close","Adjusted close","Volume"],
  cash:["Ex-date","Original per share","Adjusted per share","Currency","Payment","Record","Declared"],
  splits:["Ex-date","New / old"],
  flags:["Date","Reason","Gap (bp)","Cash diagnostic"],
  gaps:["Missing session"], excluded:["Excluded zero-volume quote"]
};
const pageSize = 12;
function records() {
  const kind = $("kind").value;
  const series = kind === "gaps" ? fund.missing.map(d => [d]) :
                 kind === "excluded" ? fund.excluded.map(d => [d]) : fund[kind];
  const rows = valid() ? series.filter(inRange).reverse() : [];
  const last = Math.min(offset + pageSize, rows.length);
  text("page", rows.length ? (offset+1)+"–"+last+" of "+rows.length :
    valid() ? "No records in range" : "Check dates");
  $("next").disabled = last >= rows.length;
  $("prev").disabled = offset <= 0;
  table("records", columns[kind], rows.slice(offset, last));
  text("note", ({
    prices:"Volume basis · "+fund.volume, flags:"A diagnostic can explain a difference without verifying a price.",
    cash:"EODHD unadjustedValue and value as delivered. Adjusted amounts may use a later share basis. Blank dates are unavailable.",
    splits:"Empty responses alone cannot establish a split-free period.",
    gaps:"Missing sessions are never filled.", excluded:"Excluded quotes can overlap missing sessions."
  })[kind]);
}

const svg = $("chart"), cursor = $("cursor");
function draw(tag, attrs, label) {
  const el = document.createElementNS(svg.namespaceURI, tag);
  for (const [attr,value] of Object.entries(attrs)) el.setAttribute(attr,value);
  if (label) el.textContent = label;
  svg.append(el);
  return el;
}
function plot() {
  svg.replaceChildren();
  if (!prices.length || !svg.clientWidth) return;
  const w = svg.clientWidth, h = svg.clientHeight;
  const values = prices.flatMap(p => [+p[1], +p[2]]);
  const lo = Math.min(...values), hi = Math.max(...values);
  const x = i => 5 + (w-10)*(prices.length===1 ? .5 : i/(prices.length-1));
  const y = v => 24 + (h-56)*(hi===lo ? .5 : (hi-v)/(hi-lo));
  for (const v of new Set([hi,(hi+lo)/2,lo])) {
    draw("line",{x1:0,x2:w,y1:y(v),y2:y(v),stroke:"#36414c"});
    draw("text",{x:1,y:y(v)-6},v.toFixed(2));
  }
  draw("text",{x:0,y:h-4},prices[0][0]);
  if (prices.length>1) draw("text",{x:w,y:h-4,"text-anchor":"end"},prices.at(-1)[0]);
  // Session spacing. Start a new subpath after every interval with missing closes.
  let nextGap = 0;
  const breaks = prices.map(([date],i) => {
    const first = nextGap;
    while (gaps[nextGap] < date) ++nextGap;
    return i === 0 || first !== nextGap;
  });
  const colors = ["#60e4bd","#a6baff"];
  colors.forEach((stroke,k) => {
    const d = prices.map((p,i)=>(breaks[i]?"M":"L")+x(i).toFixed(2)+" "+y(p[k+1]).toFixed(2)).join(" ");
    draw("path",{d,fill:"none",stroke,"stroke-width":1.7,"stroke-dasharray":k?"5 3":"none"});
    prices.forEach((p,i) => {
      if (breaks[i] && (i===prices.length-1 || breaks[i+1]))
        draw("circle",{cx:x(i),cy:y(p[k+1]),r:2,fill:stroke});
    });
  });
  const line = draw("line",{y1:10,y2:h-24,stroke:"#ccd5df","stroke-dasharray":"3 3"});
  const points = colors.map(fill => draw("circle",{r:4,fill}));
  cursor.oninput = () => {
    const i = +cursor.value, p = prices[i];
    line.setAttribute("x1", x(i));
    line.setAttribute("x2", x(i));
    points.forEach((dot,k) => {
      dot.setAttribute("cx",x(i));
      dot.setAttribute("cy",y(p[k+1]));
    });
    const label = p[0]+" · Raw "+p[1]+" · Adjusted "+p[2];
    text("quote",label);
    cursor.setAttribute("aria-valuetext",label);
  };
  svg.onpointerdown = svg.onpointermove = e => {
    cursor.value = Math.round((e.clientX-svg.getBoundingClientRect().left-5)/(w-10)*(prices.length-1));
    cursor.oninput();
  };
  cursor.oninput();
}

const start = $("start"), end = $("end");
const valid = () => start.value && end.value && start.validity.valid && end.validity.valid && start.value <= end.value;
const inRange = ([date]) => date >= start.value && date <= end.value;
function update() {
  prices = valid() ? fund.prices.filter(inRange) : [];
  gaps = valid() ? fund.missing.filter(d => inRange([d])).sort() : [];
  $("plot").hidden = !prices.length;
  text("summary", !valid() ? "Choose ordered dates within coverage." :
    (prices.length ? prices.length.toLocaleString("en-US")+" closes" : "No prices in range") +
    " · "+gaps.length+" missing · "+fund.cash.filter(inRange).length+" dividends · "+
    fund.splits.filter(inRange).length+" splits · "+fund.flags.filter(inRange).length+" flags");
  svg.setAttribute("aria-label",fund.ticker+" raw and adjusted closing prices by observed session. "+
    $("summary").textContent+". Use the slider or Prices table for exact values.");
  cursor.max = String(Math.max(prices.length-1,0));
  cursor.value = cursor.max;
  plot();
  offset = 0;
  records();
}
function reset() {
  start.value = start.min = end.min = fund.first;
  end.value = end.max = start.max = fund.last;
  update();
}
function select(f) {
  fund = f;
  for (const b of $("list").children) b.setAttribute("aria-current",String(b.value===f.ticker));
  text("ticker",f.ticker);
  const blocked = f.status !== "REFERENCE_CANDIDATE";
  text("status",blocked ? "Reference blocked" : "Reference candidate only");
  $("status").className = blocked ? "warn" : "raw";
  text("coverage",f.first+" – "+f.last+" · "+f.prices.length.toLocaleString("en-US")+" closes · "+
    f.missing.length+" missing · "+f.excluded.length+" excluded");
  text("risk","Full capture · Intake "+f.intake+" · "+f.blockers.length+" blockers · "+f.warnings.length+" warnings");
  $("issues").replaceChildren(...f.blockers.map(v => node("li","Blocker · "+v)),
    ...f.warnings.map(v => node("li","Warning · "+v)),
    node("li","Research requires separate qualification and owner approval."));
  $("source").replaceChildren();
  for (const [title,value] of [["Retrieved",f.captured],["Snapshot SHA-256",f.snapshot],["Receipt SHA-256",f.receipt]]) {
    $("source").append(node("dt",title),node("dd",value));
  }
  table("endpoints",["Source","From","Through","Rows","Received","SHA-256"],f.endpoints);
  text("comparison-note",f.comparisons.length ?
    "Price counts use shared sessions. Action changes include missing events and revised terms within shared request dates." :
    "No other delivery available for comparison.");
  $("comparisons").parentElement.hidden = !f.comparisons.length;
  const changes = action => action.window ? action.changed_dates.join(", ") || "None" : "No overlap";
  table("comparisons",["Shared closes","Raw changes","Adjusted changes","First price change",
    "Dividend changes","Split changes","Other snapshot"],
    f.comparisons.map(c => [c.overlap,c.raw_changes,c.adjusted_changes,c.first_difference,
      changes(c.dividends),changes(c.splits),c.other]));
  reset();
}
function filter() {
  const mode = $("filter").value;
  const visible = funds.filter(f => f.ticker.includes($("search").value.trim().toUpperCase()) &&
    (mode==="all" || mode===f.status || (mode==="gaps" && f.missing.length) || (mode==="flags" && f.flags.length)));
  text("count",visible.length+" / "+funds.length);
  $("list").replaceChildren(...visible.map(f => {
    const btn = node("button",f.ticker);
    btn.value = f.ticker;
    btn.append(node("small",f.missing.length ? f.missing.length+" gaps" : f.flags.length+" flags"));
    btn.onclick = () => select(f);
    return btn;
  }));
  $("empty").hidden = !!visible.length;
  $("fund").hidden = !visible.length;
  if (visible.length) select(visible.includes(fund) ? fund : visible[0]);
}
$("next").onclick = () => { offset += pageSize; records(); };
$("prev").onclick = () => { offset -= pageSize; records(); };
$("kind").onchange = () => { offset = 0; records(); };
$("search").oninput = $("filter").onchange = filter;
$("reset").onclick = reset;
start.oninput = end.oninput = update;
new ResizeObserver(plot).observe(svg);
filter();
