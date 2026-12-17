"use strict";
(() => {
  const byId = id => document.getElementById(id);
  if (window.parent !== window) {
    document.body.classList.add("embedded");
    new ResizeObserver(() => {
      const height = Math.ceil(document.body.getBoundingClientRect().height);
      window.parent.postMessage({type:"quantlab-height", height}, "*");
    }).observe(document.body);
  }
  if (!byId("paths")) return;
  const {dates, paths, trades, pair} = JSON.parse(byId("paths").textContent);
  const chart = byId("plot"), slider = document.querySelector("input");
  const tabs = [...document.querySelectorAll(".tabs button")];
  const labels = ["Wealth after costs in USD", "Loss from each portfolio’s prior high",
    "Cumulative turnover including entry", "Cumulative costs in USD including entry",
    "SPY allocation after the close"];
  const dollars = new Intl.NumberFormat("en-US", {style:"currency", currency:"USD"});
  const percent = new Intl.NumberFormat("en-US", {style:"percent", minimumFractionDigits:2});
  const ns = "http://www.w3.org/2000/svg";
  const keys = pair.map(([key])=>key), last = dates.length - 1, left = 54;
  let metric = 0, right, x, y, marker, dots;
  function add(tag, attrs, label) {
    const el = document.createElementNS(ns, tag);
    for (const [k,v] of Object.entries(attrs)) el.setAttribute(k,v);
    if (label != null) el.textContent = label;
    chart.append(el);
    return el;
  }
  function select(index) {
    const fmt = metric === 0 || metric === 3 ? dollars : percent;
    slider.value = index;
    marker.setAttribute("x1", x(index)); marker.setAttribute("x2", x(index));
    document.querySelector("time").textContent = dates[index];
    keys.forEach((key,k) => {
      const value = paths[key][index][metric];
      byId(key).textContent = fmt.format(value || 0);
      dots[k].setAttribute("cx",x(index)); dots[k].setAttribute("cy",y(value));
    });
    const trade = trades[dates[index]] || "No trades at this close";
    byId("trade").textContent = trade;
    const readings = pair.map(([key,label])=>label + " " + byId(key).textContent);
    slider.setAttribute("aria-valuetext", [dates[index], ...readings, trade].join(", "));
  }
  function draw() {
    const w = chart.clientWidth, h = chart.clientHeight;
    if (w < 100 || h < 100) return;
    const bottom = h - 27, top = 13;
    right = w - 12;
    let lo = 0, hi = 0;
    for (const key of keys) for (const row of paths[key]) {
      lo = Math.min(lo,row[metric]); hi = Math.max(hi,row[metric]);
    }
    const raw = (hi-lo || (metric === 1 ? .01 : 1))/5;
    const unit = 10 ** Math.floor(Math.log10(raw));
    const step = ([1,1.5,2,2.5,3,4,5,6,8,10].find(n => n*unit >= raw) || 10)*unit;
    lo = Math.floor(lo/step)*step; hi = Math.ceil(hi/step)*step;
    if (hi === lo) { if (metric === 1) lo = -step; else hi = step; }
    x = i => left + i*(right-left)/last;
    y = n => top + (hi-n)*(bottom-top)/(hi-lo);
    chart.replaceChildren();
    chart.setAttribute("aria-label",labels[metric]);
    byId("caption").textContent = labels[metric] + " · Move across the chart or use the slider to inspect a close.";
    const axis = new Intl.NumberFormat("en-US",{style:metric === 0 || metric === 3 ? "currency" : "percent",
      currency:"USD", maximumFractionDigits:step < 1 ? 2 : 1, minimumFractionDigits:0, notation:"compact"});
    for(let i=0; i<=Math.round((hi-lo)/step); i++) {
      const value = lo + i*step, pos = y(value);
      add("line",{x1:left,x2:right,y1:pos,y2:pos,stroke:"var(--line)"});
      add("text",{x:left-8,y:pos+4,"text-anchor":"end"},axis.format(Math.abs(value)<step/1000 ? 0 : value));
    }
    const sameYear = dates[0].slice(0,4) === dates[last].slice(0,4);
    const sections = Math.max(1,Math.min(last,Math.floor((right-left)/85)));
    const yearSpan = Number(dates[last].slice(0,4)) - Number(dates[0].slice(0,4));
    const shortCrossYear = !sameYear && last < 252;
    const stepYears = Math.max(1,Math.ceil(yearSpan / sections));
    let previous = -Infinity;
    dates.forEach((day,i) => {
      if (sameYear || shortCrossYear) {
        if (i !== last && i % Math.ceil(last/sections) !== 0) return;
      } else if (i && i !== last) {
        if (day.slice(0,4) === dates[0].slice(0,4) || day.slice(0,4) === dates[i+1].slice(0,4) ||
            (Number(day.slice(0,4))-Number(dates[0].slice(0,4))) % stepYears) return;
      }
      const gap = shortCrossYear ? 100 : 60;
      if (i !== last && (x(i)-previous < gap || right-x(i) < gap)) return;
      const label = shortCrossYear ? day : sameYear ? day.slice(5) : day.slice(0,4);
      add("text",{x:x(i),y:h-6,"text-anchor":i===last?"end":i?"middle":"start"},label);
      previous=x(i);
    });
    const colors = ["var(--a)", "var(--b)"];
    keys.forEach((key,k)=>{
      const d = paths[key].map((row,i)=>(i?"L":"M")+x(i).toFixed(2)+" "+y(row[metric]).toFixed(2)).join("");
      if (!k) add("path",{d:d+"L"+right+" "+y(0)+"L"+left+" "+y(0)+"Z",fill:colors[k],opacity:.065});
      add("path",{d,fill:"none",stroke:colors[k],"stroke-width":1.8,"stroke-linejoin":"round",
        "stroke-dasharray":k ? "6 2" : "none"});
    });
    marker = add("line",{y1:top,y2:bottom,stroke:"var(--dim)","stroke-dasharray":"3 3"});
    dots = colors.map(fill=>add("circle",{r:4,fill,stroke:"var(--paper)","stroke-width":1.5}));
    select(Number(slider.value));
  }
  tabs.forEach((tab,i)=>tab.addEventListener("click",()=>{
    metric=i;
    tabs.forEach((t,k)=>t.setAttribute("aria-pressed",String(k===i)));
    draw();
  }));
  for (const button of document.querySelectorAll("[data-session]")) {
    button.addEventListener("click", () => {
      slider.value = button.dataset.session;
      tabs[1].click();
      slider.focus({preventScroll:true});
      chart.scrollIntoView({block:"center"});
    });
  }
  function inspect(e){
    const offset = e.clientX-chart.getBoundingClientRect().left-left;
    select(Math.max(0,Math.min(last,Math.round(last*offset/(right-left)))));
  }
  chart.addEventListener("pointermove",inspect);
  chart.addEventListener("pointerdown",inspect);
  slider.addEventListener("input",()=>select(Number(slider.value)));
  new ResizeObserver(draw).observe(chart);
  draw();
})();