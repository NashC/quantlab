"use strict";
window.labData = JSON.parse(document.getElementById("lab-data").textContent);
(() => {
  const get = id => document.getElementById(id);
  const tabs = Array.from(get("lab-tabs").children);
  function show(tab) {
    for (const item of tabs) {
      const selected = item === tab;
      item.tabIndex = selected ? 0 : -1;
      item.setAttribute("aria-selected", String(selected));
      get(item.getAttribute("aria-controls")).hidden = !selected;
    }
    tab.focus();
  }
  tabs.forEach((tab, i) => {
    tab.addEventListener("click", () => show(tab));
    tab.addEventListener("keydown", event => {
      const n = tabs.length;
      const target = {ArrowLeft:(i+n-1)%n, ArrowRight:(i+1)%n, Home:0, End:n-1}[event.key];
      if (target !== undefined) {
        event.preventDefault();
        show(tabs[target]);
      }
    });
  });
  get("theme").addEventListener("click", () => document.documentElement.classList.toggle("dark"));
  get("lab-id").textContent = window.labData.demo.snapshot_sha256;
  get("risk-edit").addEventListener("click", () => show(get("tab-allocation")));

  const {risk} = window.labData;
  const methods = {risk_parity:"Risk parity", equal_weight:"Equal weight", minimum_variance:"Minimum variance"};
  const pct = x => (100*x).toFixed(1) + "%";
  const multiple = x => x.toFixed(3) + "×";
  const sessions = series => series ? series.p50 + " sessions" : "No paths";
  function band(title, note, selected, control, format) {
    const low = Math.min(selected.p05, control.p05);
    const high = Math.max(selected.p95, control.p95);
    const pos = value => high === low ? 50 : (value-low)/(high-low)*100;
    function row(label, series, color) {
      return `<div class="risk-range-label"><span>${label}</span><b>Median ${format(series.p50)}</b></div>
        <div class="risk-track" style="--series:var(--${color})" aria-hidden="true">
          <i style="left:${pos(series.p05)}%;width:${pos(series.p95)-pos(series.p05)}%"></i>
          <b style="left:${pos(series.p50)}%"></b>
        </div>
        <div class="risk-bounds"><span>P05 · ${format(series.p05)}</span><span>P95 · ${format(series.p95)}</span></div>`;
    }
    return `<article class="lab-card risk-chart"><h2>${title}</h2><p class="lab-note">${note}</p>
      ${row("Selected", selected, "accent")}${row("Equal weight", control, "spy")}</article>`;
  }

  function episodes(title, values) {
    const worst = values.worst_episode, open = values.underwater_at_horizon;
    const rows = [
      ["Deepest loss recovered", worst.recovered_paths],
      ["Deepest loss still open", worst.censored_paths],
      ["No drawdown", worst.no_drawdown_paths],
      ["Median peak to recovery", sessions(worst.peak_to_recovery_sessions)],
      ["Median longest time below peak", sessions(values.longest_underwater_sessions)],
      ["Below peak at end", open.paths],
      ["Median age of open declines", sessions(open.age_sessions)],
    ];
    return `<article class="lab-card risk-episodes"><h2>${title}</h2>
      <dl>${rows.map(([name,value]) => `<div><dt>${name}</dt><dd>${value}</dd></div>`).join("")}</dl></article>`;
  }

  function matched(pair, n) {
    const {counts, return_gap, drawdown_relief} = pair;
    const rows = ["Higher", "Same", "Lower"];
    const points = x => (100 * x).toFixed(2).replace(/^-0\.00$/, "0.00") + " pp";
    const summary = counts[1][1] === n
      ? "Both portfolios had the same return and maximum drawdown on every path."
      : `${counts[0][0]} of ${n} paths had a higher return and a smaller drawdown.
         ${counts[2][0]} had a lower return and a smaller drawdown.`;
    return `<article class="lab-card lab-pair risk-matched">
      <div><h2>Same paths vs equal weight</h2>
        <p class="lab-note">Count paths by total return and maximum drawdown.
          Both portfolios start with the same wealth and face the same asset returns.</p>
        <p id="risk-pair-summary">${summary}</p>
      </div>
      <table aria-label="Paths by total return and drawdown relative to equal weight">
        <thead><tr><th scope="col">Return</th><th scope="col">Smaller loss</th>
          <th scope="col">Same loss</th><th scope="col">Larger loss</th></tr></thead>
        <tbody>${counts.map((row, i) => `<tr><th scope="row">${rows[i]}</th>
          ${row.map(value => `<td>${value}</td>`).join("")}</tr>`).join("")}</tbody>
      </table>
      <p class="lab-note">Median paired return gap <b>${points(return_gap.p50)}</b> ·
        Median paired drawdown relief <b>${points(drawdown_relief.p50)}</b>.
        We subtract within each path before taking medians. Positive relief means a smaller drawdown.
        Both differences are in percentage points.</p>
    </article>`;
  }

  let mandate;
  function update() {
    const {method, floor, cap, shrinkage} = mandate;
    const key = [floor, cap, shrinkage].map(x => Math.round(x*100)).join("/");
    const links = risk.links[key], scenario = risk.results[links[method]];
    const model = get("risk-model").value, cutoff = get("risk-threshold").value;
    const chosen = scenario.models[model], control = risk.results[links.equal_weight].models[model];
    const weights = Object.entries(scenario.weights).map(([s,w]) => s + " " + (w*100).toFixed(2) + "%");
    get("risk-method").textContent = methods[method];
    get("risk-weights").textContent = weights.join(" · ");
    get("risk-spec").textContent = `Fit from ${scenario.first_session} through ${scenario.last_session}.
      ${model === "circular_block" ? "Block length " + scenario.block_sessions + " sessions." : "Independent daily Gaussian draws."} Seed ${scenario.seed}. Bounds ${pct(floor)} to ${pct(cap)}.
      Covariance shrinkage ${pct(shrinkage)}.`;
    const metrics = [
      ["Median final wealth", d => multiple(d.terminal_wealth_multiple.p50)],
      ["Ends below entry", d => pct(d.terminal_loss_frequency)],
      ["Drawdown ≥ " + cutoff, d => pct(d.drawdown_at_least[cutoff])],
      ["Ends below peak", d => pct(d.underwater_at_horizon.frequency)],
    ];
    get("risk-output").innerHTML = `
      <p class="lab-note">${scenario.paths_per_model.toLocaleString("en-US")} simulated paths · ${scenario.horizon_sessions} sessions each · Buy and hold · Zero fees</p>
      <div class="risk-cards">${metrics.map(([label, read]) => `<article class="lab-card"><span>${label}</span>
        <strong>${read(chosen)}</strong><b>Equal weight ${read(control)}</b></article>`).join("")}</div>
      ${matched(chosen.vs_first, scenario.paths_per_model)}
      <div class="lab-pair">
        ${band("Ending wealth", "Multiple of the initial investment. Higher means more wealth.",
               chosen.terminal_wealth_multiple, control.terminal_wealth_multiple, multiple)}
        ${band("Maximum drawdown", "Largest loss from a prior peak. Higher means a deeper loss.",
               chosen.maximum_drawdown, control.maximum_drawdown, pct)}
      </div>
      <p class="lab-note">Bars span the 5th to 95th percentiles on a shared scale within each chart. Dots mark medians. Frequencies describe simulated paths only.</p>
      <div class="lab-pair">${episodes("Recovery · Selected", chosen)}${episodes("Recovery · Equal weight", control)}</div>
      <p class="lab-note">Each path contributes one deepest episode. Recovery time includes recovered episodes only. A later loss can leave a recovered path below its peak at the end. The age of those open declines is measured through the final session.</p>`;
  }
  document.addEventListener("lab-mandate", event => { mandate = event.detail; update(); });
  get("risk-model").addEventListener("change", update);
  get("risk-threshold").addEventListener("change", update);
})();
