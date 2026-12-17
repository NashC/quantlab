"use strict";
(() => {
  const byId = id => document.getElementById(id);
  const {rules, dates, controls, metrics} = JSON.parse(byId("data").textContent);
  const rule = byId("rule"), scenario = byId("case"), control = byId("control"), metric = byId("metric");
  function tone(n, key = metric.value) {
    if (key === "mean_spy_weight" || !n) return "";
    const lowerIsBetter = key === "cost_usd" || key === "turnover";
    return (n < 0) === lowerIsBetter ? "positive" : "negative";
  }
  const el = (tag, text, kind) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (kind) node.className = kind;
    return node;
  };
  function table(id, title, items) {
    const box = el("div", undefined, "metrics");
    box.setAttribute("role", "region");
    box.setAttribute("aria-label", title + " · " + metrics[metric.value]);
    box.tabIndex = 0;
    const grid = el("table"), head = grid.createTHead().insertRow();
    for (const label of [title, "Scenario", "Control", "Gap", "− / +"]) {
      const th = el("th", label);
      th.scope = "col";
      head.append(th);
    }
    const body = grid.createTBody();
    const comp = rules[rule.value].find(row => row.key === control.value);
    const scale = Math.max(...items.map(({row, i}) => Math.abs(row.periods[i][metric.value][1][control.value][1]))) || 1;
    for (const {row, label, i} of items) {
      const line = body.insertRow();
      if (id === "cases" && row.key === scenario.value) line.className = "selected";
      const th = el("th", label);
      th.scope = "row";
      line.append(th);
      const [display, differences] = row.periods[i][metric.value];
      const [gap, delta] = differences[control.value];
      line.append(el("td",display), el("td",comp.periods[i][metric.value][0]), el("td",gap,tone(delta)));
      const track = el("span",undefined,"track");
      track.setAttribute("aria-hidden","true");
      const bar = el("span", undefined, tone(delta));
      bar.style.width = 50 * Math.abs(delta) / scale + "%";
      bar.style[delta < 0 ? "right" : "left"] = "50%";
      track.append(bar);
      line.insertCell().append(track);
    }
    box.append(grid);
    byId(id).replaceChildren(el("div",metrics[metric.value],"paneltitle"),box);
  }
  function render() {
    const variants = rules[rule.value].filter(x=>!controls.includes(x.key));
    const row = variants.find(x=>x.key===scenario.value);
    const other = rules[rule.value].find(x=>x.key===control.value);
    byId("scenario-note").textContent = row.label + " · " + row.description;
    byId("control-note").textContent = other.label + " · " + other.description;
    byId("diagnostic").classList.toggle("active", control.value === "matched");
    byId("selection").textContent = rule.selectedOptions[0].text + " · " + row.label + " vs " + other.label;
    byId("scenario-hash").textContent = row.ledger_sha256;
    byId("control-hash").textContent = other.ledger_sha256;
    const cards = [];
    for (const [key, name] of Object.entries(metrics)) {
      const [display, differences] = row.periods[0][key], [gap, delta] = differences[control.value];
      const card = el("article",undefined,key===metric.value?"selected":"");
      card.append(el("h3",name),el("strong",display),el("p","Control " + other.periods[0][key][0]),el("b",gap,tone(delta,key)));
      cards.push(card);
    }
    byId("cards").replaceChildren(...cards);
    table("cases","Setting",variants.map(x=>({label:x.label,row:x,i:0})));
    table("years","Year",dates.slice(1,10).map(([start],i)=>({row,label:start.slice(0,4),i:i+1})));
    table("stress","Window",dates.slice(10).map(([a,b],i)=>({row,label:a+" to "+b,i:i+10})));
  }
  function switchRule() {
    const options = rules[rule.value];
    for (const menu of [scenario,control]) {
      const previous = menu.value;
      const rows = options.filter(x=>controls.includes(x.key)===(menu===control));
      menu.replaceChildren(...rows.map(x=>new Option(x.label, x.key)));
      if (menu === control) menu.add(new Option("Original rule", "base"));
      menu.value = Array.from(menu.options).some(x=>x.value===previous) ? previous : menu===control ? "passive" : "base";
    }
    render();
  }
  metric.replaceChildren(...Object.entries(metrics).map(([key,name])=>new Option(name,key)));
  rule.addEventListener("change",switchRule);
  for (const menu of [scenario,control,metric]) menu.addEventListener("change",render);
  switchRule();
})();
