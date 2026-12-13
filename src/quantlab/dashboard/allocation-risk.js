;(function () {
  "use strict";

  // Reuse the Python sample moments. Rebalancing dates and transaction costs
  // belong only to the realized paths, never to this constant-weight exposure.
  function allocationRisk(sample, weights) {
    const missing = {portfolio_volatility:null, diversification_ratio:null, variance_shares:null};
    if (sample.observations < 2 || !sample.covariance) return missing;
    const weighted = values => values.reduce((sum, x, i) => sum + x * weights[i], 0);
    const marginal = sample.covariance.map(weighted);
    const variance = weighted(marginal);
    const average = weighted(sample.asset_volatility);
    if (!Number.isFinite(variance) || !Number.isFinite(average))
      throw new Error("Invalid sample moments");
    // The two dot products can leave either sign of residual for a hedge.
    // Scale by the unhedged volatility so small standalone risks survive.
    const uncertainty = 2 * Number.EPSILON * weights.length * average ** 2;
    if (variance < -uncertainty) throw new Error("Negative portfolio variance");
    if (variance === 0) return {...missing, portfolio_volatility:0};
    if (variance <= uncertainty) return missing;
    const volatility = Math.sqrt(variance);
    const shares = marginal.map((x, i) => weights[i] ? weights[i] * x / variance : 0);
    if (Math.abs(shares.reduce((a,b) => a+b, 0) - 1) > 1e-10)
      throw new Error("Risk contributions failed to reconcile");
    return {
      portfolio_volatility:volatility,
      diversification_ratio:average / volatility,
      variance_shares:shares
    };
  }

  const layout = `
    <div class="risk-heading">
      <div>
        <h2>Diversification</h2>
        <p class="sub">Risk assumes constant target weights. Schedules and fees affect only the simulated paths above.</p>
      </div>
      <label>Sample
        <select id="riskSample">
          <option value="full">Full period</option>
          <option value="stress">SPY in stress</option>
          <option value="ordinary">SPY outside stress</option>
          <option value="trailing">Last 63 returns</option>
        </select>
      </label>
    </div>
    <p class="sub risk-period" role="status"><strong id="riskCount"></strong><span id="riskDates"></span></p>
    <div class="risk-panels">
      <article>
        <div class="risk-heading">
          <h3>Return correlations</h3>
          <div class="risk-scale">−1<i></i>0<i></i>+1</div>
        </div>
        <div class="risk-scroll" tabindex="0" role="region" aria-label="Scroll through ETF correlations">
          <table id="correlationMatrix" aria-label="Pearson correlation of session returns"></table>
        </div>
        <p class="sub"><span class="risk-hint">Scroll sideways to see every ETF. </span>Positive values indicate a tendency to move together. Negative values indicate opposite moves. A dash means the estimate is undefined.</p>
      </article>
      <article>
        <h3>Portfolio risk</h3>
        <div id="riskSummary"></div>
        <table id="riskContributions" aria-label="Share of portfolio variance by ETF"></table>
        <p class="sub">Target shows capital weight. Risk shows the share of portfolio variance. Negative shares offset risk. A dash marks an undefined or numerically uncertain estimate. The diversification ratio divides weighted average ETF volatility by portfolio volatility.</p>
      </article>
    </div>`;

  function add(parent, tag, text) {
    const el = document.createElement(tag);
    if (text != null) el.textContent = text;
    parent.append(el);
    return el;
  }

  function metric(cell, value, format) {
    cell.dataset.value = value ?? "";
    cell.textContent = value == null ? "—" : format(value);
  }

  function matrix(table, symbols, sample) {
    table.replaceChildren();
    const headings = table.createTHead().insertRow();
    add(headings, "th");
    for (const symbol of symbols) add(headings, "th", symbol).scope = "col";
    const body = table.createTBody();
    symbols.forEach((symbol, i) => {
      const row = body.insertRow();
      add(row, "th", symbol).scope = "row";
      symbols.forEach((other, j) => {
        const value = sample.correlation?.[i][j];
        const cell = row.insertCell();
        cell.dataset.row = symbol;
        cell.dataset.col = other;
        metric(cell, value, x => Math.abs(x) < .005 ? "0.00" : x.toFixed(2));
        cell.title = symbol + " / " + other + " · " + (value == null ? "Undefined" : value.toFixed(5));
        if (value != null) {
          cell.style.setProperty("--hue", value < 0 ? "var(--mix)" : "var(--green)");
          cell.style.setProperty("--intensity", 4 + 45 * Math.abs(value) + "%");
        }
      });
    });
  }

  function contributions(root, symbols, portfolios, sample) {
    const risks = portfolios.map(p => allocationRisk(sample, p.weights));
    const summary = root.querySelector("#riskSummary");
    summary.replaceChildren();
    risks.forEach((risk, i) => {
      const item = add(summary, "div");
      item.dataset.side = i;
      add(item, "strong", portfolios[i].name);
      for (const [key, label, format] of [
        ["portfolio_volatility", "Daily volatility", x => (100*x).toFixed(3) + "%"],
        ["diversification_ratio", "Diversification ratio", x => x.toFixed(2) + "×"]
      ]) {
        const line = add(item, "div");
        add(line, "span", label);
        const value = add(line, "b");
        value.dataset.metric = key;
        metric(value, risk[key], format);
      }
    });

    const table = root.querySelector("#riskContributions");
    table.replaceChildren();
    const head = table.createTHead();
    const headings = head.insertRow();
    const etf = add(headings, "th", "ETF");
    etf.scope = "col";
    etf.rowSpan = 2;
    const labels = head.insertRow();
    portfolios.forEach(p => {
      const group = add(headings, "th", p.name);
      group.colSpan = 2;
      group.scope = "colgroup";
      add(labels, "th", "Target").scope = "col";
      add(labels, "th", "Risk").scope = "col";
    });
    const body = table.createTBody();
    const max = Math.max(1, ...risks.flatMap(r => (r.variance_shares ?? []).map(Math.abs)));
    symbols.forEach((symbol, i) => {
      const row = body.insertRow();
      row.dataset.symbol = symbol;
      add(row, "th", symbol).scope = "row";
      risks.forEach((risk, side) => {
        const target = row.insertCell();
        target.dataset.target = side;
        metric(target, portfolios[side].weights[i], x => Number((100*x).toFixed(2)) + "%");
        const share = risk.variance_shares?.[i];
        const cell = row.insertCell();
        cell.dataset.side = side;
        metric(cell, share, x => {
          if (x && Math.abs(x) < .00005) return (100*x).toPrecision(1) + "%";
          return (100*x).toFixed(2) + "%";
        });
        if (share != null) {
          cell.style.setProperty("--share", 100 * Math.abs(share) / max + "%");
          if (share < 0) cell.classList.add("offset");
        }
      });
    });
  }

  function renderAllocationRisk(root, data, portfolios) {
    if (!root.querySelector("#riskSample")) root.innerHTML = layout;
    const select = root.querySelector("#riskSample");
    const update = () => {
      const sample = data.samples[select.value];
      const period = {
        full:"All close-to-close intervals.",
        stress:"SPY started each interval at least 10% below its running peak.",
        ordinary:"SPY started each interval less than 10% below its running peak.",
        trailing:"From the close on " + data.dates.at(-64) + " through " + data.dates.at(-1) + "."
      };
      root.querySelector("#riskCount").textContent = sample.observations + (sample.observations === 1 ? " return" : " returns");
      root.querySelector("#riskDates").textContent = period[select.value];
      matrix(root.querySelector("#correlationMatrix"), data.symbols, sample);
      contributions(root, data.symbols, portfolios, sample);
    };
    select.onchange = update;
    update();
  }

  if (typeof module !== "undefined") module.exports = {allocationRisk};
  else Object.assign(window, {allocationRisk, renderAllocationRisk});
})();
