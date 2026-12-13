;(function () {
  "use strict";

  const percent = x => (100 * x).toFixed(0) + "%";
  const probability = x => x == null ? "Unavailable" : x.toFixed(4);
  function basis(x, precision = 3) {
    const value = Math.abs(10000 * x).toFixed(precision);
    return (Number(value) === 0 ? "" : x < 0 ? "−" : "+") + value;
  }

  function points(value) {
    const amount = Math.abs(value * 100).toFixed(2);
    return (Number(amount) === 0 ? "" : value < 0 ? "−" : "+") + amount + " pp";
  }

  // Keep zero and both bands on one fixed axis as the user changes scope.
  function axis(trials) {
    const values = trials.flatMap(t => [t.mean_daily_excess, ...(t.basic_ci || []), ...(t.simultaneous_ci || [])]);
    const limit = Math.max(1, Math.ceil(10000 * Math.max(...values.map(Math.abs))));
    return {limit, position:x => (50 + x * 500000 / limit) + "%"};
  }

  function describe(trial, band) {
    const bounds = trial[band], delta = trial.change_from_previous;
    return {
      mean:basis(trial.mean_daily_excess) + " bp",
      interval:bounds ? bounds.map(x => basis(x)).join(" to ") + " bp" : "Unavailable",
      sensitivity:delta == null ? "First setting" : basis(delta, 4) + " bp" + (trial.sign_reversal ? " · sign changed" : ""),
      raw:probability(trial.p_one_sided), holm:probability(trial.p_holm),
      outcome:trial.status === "NO_VARIATION" ? "No resample variation. Inference withheld." :
        trial.reject_nonpositive ? "The positive excess return passes the Holm test." :
        "Insufficient evidence of a positive excess return."
    };
  }

  if (typeof module !== "undefined") {
    module.exports = {axis, describe, points};
    return;
  }

  const root = document.getElementById("lab-stats");
  const {inference, observed, cap, entry} = window.labData.demo;
  const {trials, settings} = inference;
  const {block, draws, family_size, alpha} = settings;
  const {limit, position} = axis(trials);
  const means = trials.map(t => t.mean_daily_excess);
  const spread = (10000 * (Math.max(...means) - Math.min(...means))).toFixed(4);
  const find = selector => root.querySelector(selector);
  const control = observed.equal_weight;
  const asPercent = x => (100 * x).toFixed(3) + "%";

  root.innerHTML = `
    <article class="lab-card">
      <div class="stats-head">
        <div>
          <div class="lab-kicker">Parameter sensitivity</div>
          <h2>Risk parity vs equal weight</h2>
          <p class="lab-note">Fixed 0% floor and ${percent(cap)} cap per ETF, independent of optimizer settings.</p>
        </div>
        <div class="lab-controls">
          <label>Covariance shrinkage
            <select id="stats-shrinkage">${trials.map(t =>
              `<option value="${t.parameter}" ${t.parameter === .5 ? "selected" : ""}>${percent(t.parameter)}</option>`
            ).join("")}</select>
          </label>
          <label>${percent(1 - alpha)} confidence interval
            <select id="stats-band">
              <option value="simultaneous_ci">Simultaneous</option>
              <option value="basic_ci">Pointwise</option>
            </select>
          </label>
        </div>
      </div>
      <div class="stats-plot" role="group" aria-label="Mean daily excess return and intervals in basis points">
        <div class="stats-axis lab-note" aria-hidden="true">
          <span>Shrinkage</span><span><span>−${limit}</span><span>0</span><span>+${limit}</span></span><span>Mean per day</span>
        </div>
        ${trials.map(t => `
          <button type="button" class="stats-row">
            <span>${percent(t.parameter)}</span>
            <span class="stats-track" aria-hidden="true"><i></i><b style="left:${position(t.mean_daily_excess)}"></b></span>
            <span>${basis(t.mean_daily_excess)} bp</span>
          </button>`).join("")}
      </div>
      <p class="lab-note">The daily means span ${spread} bp across all ${family_size} settings. <span id="stats-scope"></span></p>
      <div class="stats-readout" role="status" aria-atomic="true">
        <span>Mean daily excess<strong id="stats-mean"></strong></span>
        <span>${percent(1 - alpha)} interval<strong id="stats-interval"></strong></span>
        <span>Change from prior setting<strong id="stats-delta"></strong></span>
      </div>
    </article>
    <div class="lab-pair">
      <article class="lab-card">
        <h2>Test for positive excess return</h2>
        <dl class="stats-tests">
          <dt>One-sided p</dt><dd id="stats-raw"></dd>
          <dt>Holm-adjusted p</dt><dd id="stats-holm"></dd>
          <dt>Family threshold</dt><dd>${percent(alpha)}</dd>
        </dl>
        <p id="stats-outcome"></p>
        <p class="lab-note">Holm adjusts for all ${family_size} settings. Changing the two-sided interval leaves the tests unchanged.</p>
      </article>
      <article class="lab-card">
        <h2>Synthetic holding period</h2>
        <table aria-label="Buy and hold outcomes">
          <thead><tr><th scope="col">Portfolio</th><th scope="col">Total return</th><th scope="col">Max drawdown</th></tr></thead>
          <tbody>
            <tr><th scope="row" id="stats-name"></th><td id="stats-return"></td><td id="stats-drawdown"></td></tr>
            <tr><th scope="row">Equal weight</th><td>${asPercent(control.terminal_wealth_multiple - 1)}</td><td>${asPercent(control.maximum_drawdown)}</td></tr>
          </tbody>
        </table>
        <p id="stats-gaps" class="lab-note" role="status"></p>
        <p class="lab-note">Buy and hold from ${entry} through ${inference.through}, with zero fees. Drawdown shows loss magnitude. The return test cannot establish drawdown protection.</p>
        <button type="button" class="btn" id="stats-inspect">Load in optimizer →</button>
        <p class="lab-note">Replaces your optimizer settings with this fixed risk parity case.</p>
      </article>
    </div>
    <p class="lab-note">The dots show the arithmetic mean of ${inference.sessions} daily return differences in basis points (1 bp = 0.01%).
      The bootstrap draws ${draws.toLocaleString("en-US")} paired samples using circular blocks of ${block} sessions.
      One synthetic period cannot establish real-world performance.</p>`;

  const selection = find("#stats-shrinkage");
  const scope = find("#stats-band");
  const rows = root.querySelectorAll(".stats-row");
  function update() {
    const trial = trials[selection.selectedIndex];
    const band = scope.value;
    const values = describe(trial, band);
    const path = observed[trial.parameter];
    find("#stats-scope").textContent = band === "simultaneous_ci"
      ? "Bars show uncertainty across the whole grid. The vertical line marks zero excess return. Select a row to inspect it."
      : "Bars show uncertainty for each setting separately. The vertical line marks zero excess return. Select a row to inspect it.";
    find("#stats-mean").textContent = values.mean;
    find("#stats-interval").textContent = values.interval;
    find("#stats-delta").textContent = values.sensitivity;
    find("#stats-raw").textContent = values.raw;
    find("#stats-holm").textContent = values.holm;
    find("#stats-outcome").textContent = values.outcome;
    find("#stats-gaps").textContent =
      `Return gap ${points(path.terminal_wealth_multiple - control.terminal_wealth_multiple)} · ` +
      `Drawdown relief ${points(control.maximum_drawdown - path.maximum_drawdown)}. ` +
      "Positive relief means a smaller maximum loss. Both differences are in percentage points.";
    find("#stats-name").textContent = "Risk parity · " + percent(trial.parameter);
    find("#stats-return").textContent = asPercent(path.terminal_wealth_multiple - 1);
    find("#stats-drawdown").textContent = asPercent(path.maximum_drawdown);
    rows.forEach((row, i) => {
      const t = trials[i], bounds = t[band], label = describe(t, band);
      row.setAttribute("aria-pressed", String(t === trial));
      row.setAttribute("aria-label", `${percent(t.parameter)} shrinkage, mean ${label.mean}, interval ${label.interval}`);
      const bar = row.querySelector("i");
      bar.hidden = !bounds;
      if (bounds) {
        bar.style.left = position(bounds[0]);
        bar.style.right = position(-bounds[1]);
      }
    });
  }
  rows.forEach((row, i) => row.addEventListener("click", () => {
    selection.selectedIndex = i;
    update();
  }));
  find("#stats-inspect").addEventListener("click", () => {
    document.dispatchEvent(new CustomEvent("lab-inspect-parity", {detail:100 * trials[selection.selectedIndex].parameter}));
  });
  selection.addEventListener("change", update);
  scope.addEventListener("change", update);
  update();
})();
