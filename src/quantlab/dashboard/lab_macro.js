(() => {
  "use strict";
  const root = document.getElementById("lab-macro");
  const {decisions} = window.labData.macro;
  const indicators = {
    cpi: {key: "cpi_yoy_percent", title: "CPI inflation", detail: "Year over year, using the same month in each year."},
    jobs: {key: "unemployment_percent", title: "Unemployment", detail: "Seasonally adjusted share of the labor force."},
    credit: {key: "nonfinancial_cp_90d_a2p2_minus_aa_bp", title: "Credit spread",
      detail: "90-day nonfinancial commercial paper, A2/P2 minus AA in basis points. Both rates must exist on the same date."}
  };
  const date = panel => panel.at_utc.slice(0, 10);
  const label = (day, daily) => new Date(day + "T00:00:00Z").toLocaleDateString("en-US",
    {month: "short", year: "numeric", day: daily ? "numeric" : undefined, timeZone: "UTC"});
  const format = (id, value) => value === null ? "Missing" :
    id === "credit" ? Number(value).toFixed(0) + " bp" : Number(value).toFixed(2) + "%";
  let selected = "cpi";

  root.innerHTML = `
    <article class="lab-card">
      <div class="macro-top">
        <div><h2>Macro vintages</h2>
          <p class="lab-note">Each decision uses releases through the previous day in Chicago.</p></div>
        <div class="lab-controls"><label>Decision at 18:00 UTC
          <select id="macro-decision">${decisions.map(p =>
            `<option value="${date(p)}">${label(date(p), true)}</option>`).join("")}</select>
        </label></div>
      </div>
      <p class="lab-note">Vintage through <b id="macro-vintage"></b> · Choose an indicator to inspect its history.</p>
      <div class="macro-options" role="group" aria-label="Macro indicator">
        ${Object.keys(indicators).map(id => `<button type="button" id="macro-${id}"></button>`).join("")}
      </div>
    </article>
    <div class="macro-main">
      <article class="lab-card">
        <h2 id="macro-title"></h2><p class="lab-note" id="macro-description"></p>
        <div id="macro-chart"></div>
        <details id="macro-history"><summary>Observation history</summary><div></div></details>
      </article>
      <article class="lab-card macro-review" role="status" aria-atomic="true"></article>
    </div>`;

  // Equally spaced observations. Missing rows deliberately break both adjacent segments.
  function chart(rows, daily, changes) {
    const values = rows.filter(([, v]) => v !== null).map(([, v]) => Number(v));
    const revisions = changes.filter(c => c.kind === "revised" && c.previous !== null &&
      rows.some(([day]) => day === c.date));
    for (const c of revisions) values.push(Number(c.previous));
    const step = daily ? 2 : 0.25;
    const low = Math.floor(Math.min(...values) / step) * step;
    const high = Math.max(low + step, Math.ceil(Math.max(...values) / step) * step);
    const x = i => (i * 100 / (rows.length - 1)) + "%";
    const y = v => (8 + 156 * (high - v) / (high - low));
    const ticks = [high, (low + high) / 2, low].map(v => `
      <line x2="100%" y1="${y(v)}" y2="${y(v)}" stroke="var(--grid)"/>
      <text x="-8" y="${y(v)+4}" text-anchor="end">${format(selected, v)}</text>`);
    const marks = rows.map(([day, v], i) => {
      if (v === null) return `<text x="${x(i)}" y="181" fill="var(--amber)" text-anchor="middle">×</text>`;
      const line = i && rows[i-1][1] !== null ?
        `<line x1="${x(i-1)}" x2="${x(i)}" y1="${y(rows[i-1][1])}" y2="${y(v)}" stroke="var(--accent)" stroke-width="2"/>` : "";
      return line + `<circle cx="${x(i)}" cy="${y(v)}" r="4" fill="var(--accent)"><title>${label(day, daily)} · ${format(selected, v)}</title></circle>`;
    });
    const previous = revisions.map(c => {
      const i = rows.findIndex(([day]) => day === c.date);
      return `<circle cx="${x(i)}" cy="${y(c.previous)}" r="5" fill="none" stroke="var(--spy)" stroke-width="2">
        <title>Previous · ${format(selected, c.previous)}</title></circle>`;
    });
    return `<svg width="100%" height="188" aria-hidden="true">${ticks.join("")}${marks.join("")}${previous.join("")}</svg>
      ${previous.length ? '<p class="lab-note">○ Previous value at the revised observation</p>' : ""}
      <div class="macro-dates lab-note"><span>${label(rows[0][0], daily)}</span><span>${label(rows.at(-1)[0], daily)}</span></div>
      ${daily ? '<p class="lab-note">One point per reported date · × missing rate</p>' : ""}`;
  }

  function review(panel) {
    const {key, title} = indicators[selected];
    const daily = selected === "credit";
    const changes = panel.changes?.indicators[key] || [];
    const heading = panel.changes ? "Since " + label(panel.changes.since_vintage, true) : "First vintage";
    const items = changes.map(row => {
      const delta = row.change === null ? "" :
        ` (${Number(row.change) > 0 ? "+" : ""}${Number(row.change).toFixed(2)} ${daily ? "bp" : "pp"})`;
      const change = row.kind === "unavailable" ? "Missing" :
        `${format(selected, row.previous)} → ${format(selected, row.current)}${delta}`;
      return `<p>${label(row.date, daily)} · ${row.kind}<br><b>${change}</b></p>`;
    });
    if (selected === "cpi") {
      const cpi = panel.observations.CPIAUCSL;
      const base = cpi["2023-01-01"].value;
      const prior = panel.changes?.series.CPIAUCSL.find(r => r.date === "2023-01-01");
      items.push(`<p>January 2024 CPI is ${cpi["2024-01-01"].value}. The January 2023 base ${prior ?
        "changed from " + prior.previous.value + " to " + base + ", moving the annual rate by the percentage points shown above" :
        "is " + base}.</p>`);
    }
    const summary = panel.summary[key];
    const message = panel.changes ? "No changes to this indicator." : "This decision sets the comparison baseline.";
    return `<div class="lab-kicker">${heading}</div><h2>${title}</h2>
      ${changes.length ? "" : `<p>${message}</p>`}${items.join("")}
      <p class="lab-note">Last available observation · ${label(summary.last_available_date, daily)}.
      Its period starts ${summary.observation_age_days} days before the vintage. Monthly labels start on day one.</p>
      <p class="lab-note">Invented releases demonstrate historical reconstruction. Actual receipt times are unknown.</p>`;
  }

  const select = root.querySelector("#macro-decision");
  function render() {
    const panel = decisions[select.selectedIndex];
    root.querySelector("#macro-vintage").textContent = panel.vintage;
    for (const [id, {key, title}] of Object.entries(indicators)) {
      const {date, value} = panel.summary[key];
      const button = root.querySelector("#macro-" + id);
      button.setAttribute("aria-pressed", id === selected);
      button.innerHTML = `<span>${title}</span><strong>${format(id, value)}</strong>
        <span class="lab-note">${label(date, id === "credit")}</span>`;
    }
    const {key, title, detail} = indicators[selected];
    const daily = selected === "credit";
    const rows = Object.entries(panel.indicators[key]).slice(-12);
    root.querySelector("#macro-title").textContent = title;
    root.querySelector("#macro-description").textContent = detail;
    root.querySelector("#macro-chart").innerHTML = chart(rows, daily, panel.changes?.indicators[key] || []);
    root.querySelector("#macro-history div").innerHTML = `<table aria-label="${title} history">
      <thead><tr><th scope="col">Period</th><th scope="col">${title}</th><th scope="col">Input vintage</th></tr></thead><tbody>
      ${rows.map(([day, v]) => `<tr><td>${label(day, daily)}</td><td>${format(selected, v)}</td>
        <td>${panel.input_vintages[key][day] || "Unavailable"}</td></tr>`).join("")}
      </tbody></table><p class="lab-note">Input vintage is the latest date when a source value for that row took effect.
      This includes revisions, explicit missing reports and the inflation base year.</p>`;
    root.querySelector(".macro-review").innerHTML = review(panel);
  }
  select.selectedIndex = 1;
  select.addEventListener("change", render);
  for (const id of Object.keys(indicators)) {
    root.querySelector("#macro-" + id).addEventListener("click", () => { selected = id; render(); });
  }
  render();
})();
