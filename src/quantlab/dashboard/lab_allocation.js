;(() => {
  "use strict";
  const root = document.getElementById("lab-allocation");
  const data = window.labData.allocation;
  const methods = {
    risk_parity: "Risk parity",
    minimum_variance: "Minimum variance",
    equal_weight: "Equal weight"
  };
  const objective = {
    risk_parity: "Risk parity aims to give each asset an equal share of variance. Weight limits can prevent an exact match.",
    minimum_variance: "Minimum variance seeks the lowest fitted volatility within the limits. This can concentrate capital in a single asset.",
    equal_weight: "Equal weight divides capital evenly. Assets can still contribute very different amounts of risk."
  };
  const percent = (x, digits = 2) => (100 * x).toFixed(digits) + "%";
  const options = values => values.map(v => `<option value="${v}">${v}%</option>`).join("");
  const get = name => root.querySelector("#alloc-" + name);
  root.innerHTML = `
    <article class="lab-card">
      <h2>Portfolio optimizer</h2>
      <p class="lab-note">Fitted to ${data.observations} daily returns from synthetic prices · ${data.first_session} to ${data.last_session}</p>
      <div class="lab-controls">
        <label>Method<select id="alloc-method">${Object.entries(methods).map(([key, title]) =>
          `<option value="${key}">${title}</option>`).join("")}</select></label>
        <label>Asset floor<select id="alloc-floor">${options(data.floors)}</select></label>
        <label>Asset cap<select id="alloc-cap">${options(data.caps)}</select></label>
        <label>Shrinkage<select id="alloc-shrink">${options(data.shrinkages)}</select></label>
        <button class="btn" id="alloc-reset" type="button">Reset</button>
        <button class="btn primary" id="alloc-risk" type="button">Simulate risk →</button>
      </div>
      <p class="lab-note" id="alloc-objective"></p>
    </article>
    <div id="alloc-results" class="lab-pair" aria-live="polite"></div>`;

  function bar(value, color, label, id) {
    return `<div class="alloc-bar" role="img" aria-label="${label} ${percent(value)}">
      <span aria-hidden="true"><i style="width:${percent(value, 5)};background:var(--${color})"></i></span>
      <strong id="${id}">${percent(value)}</strong>
    </div>`;
  }

  function sampleShares(fit) {
    const shares = fit.sample_variance_shares;
    if (!shares) return '<p class="lab-note">Sample variance is too close to zero for reliable risk shares.</p>';
    const hedge = data.symbols.some(s => shares[s] < 0);
    return `<table aria-label="Variance shares at the same portfolio weights" class="alloc-shares">
      <thead><tr><th scope="col">Risk share</th><th scope="col">Fitted</th><th scope="col">Sample</th></tr></thead>
      <tbody>${data.symbols.map(s => `<tr><th scope="row">${s}</th><td>${percent(fit.variance_shares[s])}</td>
        <td id="alloc-sample-${s}">${percent(shares[s])}</td></tr>`).join("")}</tbody>
    </table><p class="lab-note">Sample shares use the original covariances at the same weights.
      ${hedge ? "A negative share means that holding offsets some of the other holdings’ risk." : ""}</p>`;
  }

  function chart(fit) {
    const rows = data.symbols.map(s => {
      const limit = fit.at_cap.includes(s) ? "At cap" : fit.at_floor.includes(s) ? "At floor" : "";
      return `<div class="alloc-row">
        <div><b>${s}</b>${limit ? `<small>${limit}</small>` : ""}</div>
        <div>${bar(fit.weights[s], "accent", "Target weight", "alloc-weight-" + s)}
             ${bar(fit.variance_shares[s], "spy", "Variance share", "alloc-share-" + s)}</div>
      </div>`;
    }).join("");
    const largest = data.symbols.reduce((a, b) =>
      Number(fit.weights[b]) > Number(fit.weights[a]) ? b : a);
    const highlight = get("method").value === "equal_weight"
      ? "All three assets have equal target weights."
      : `${largest} receives ${percent(fit.weights[largest])} of capital and contributes ${percent(fit.variance_shares[largest])} of fitted variance.`;
    return `<article class="lab-card">
      <h2>Capital and risk</h2>
      <div class="alloc-key lab-note">
        <span>Target weight</span><span>Fitted variance share</span><span>One third</span>
      </div>
      ${rows}
      <p class="lab-note">${highlight} The largest gap from an equal share of fitted risk is
        <b>${(100 * fit.max_share_deviation).toFixed(2)} percentage points</b>.</p>
      ${sampleShares(fit)}
    </article>`;
  }

  function comparison(group, method) {
    const rows = Object.entries(methods).map(([key, label]) => {
      const fit = group[key];
      const chosen = key === method;
      return `<tr${chosen ? ' aria-current="true"' : ""}>
        <th scope="row">${label}</th>
        <td${chosen ? ' id="alloc-volatility"' : ""}>${percent(fit.daily_volatility, 3)}</td>
        <td>${percent(fit.sample_daily_volatility, 3)}</td>
        <td>${fit.effective_holdings.toFixed(2)}</td>
      </tr>`;
    }).join("");
    return `<article class="lab-card">
      <h2>Daily volatility by method</h2>
      <p class="lab-note">Each method uses the same weight limits and training dates.</p>
      <table aria-label="Daily volatility and concentration by method">
        <thead><tr><th scope="col">Method</th><th scope="col">Fitted</th>
          <th scope="col">Sample</th><th scope="col">Effective holdings</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>
      <p class="lab-note">Shrinkage moves cross-asset covariances toward zero. Sample volatility uses the original estimates at the same target weights.</p>
      <p class="lab-note">Effective holdings measures how evenly capital is spread. Three means equal weights. One means all capital in a single asset.</p>
    </article>`;
  }

  function update() {
    const method = get("method").value;
    const floor = get("floor").value, cap = get("cap").value, shrinkage = get("shrink").value;
    const group = data.cases[[floor, cap, shrinkage].join("/")];
    get("objective").textContent = objective[method];
    get("results").innerHTML = chart(group[method]) + comparison(group, method);
    document.dispatchEvent(new CustomEvent("lab-mandate", {
      detail: {method, cap: cap / 100, shrinkage: shrinkage / 100, floor: floor / 100}
    }));
  }

  function loadParity(shrinkage) {
    get("method").value = "risk_parity";
    get("floor").value = "0";
    get("cap").value = "60";
    get("shrink").value = String(shrinkage);
    update();
  }

  root.addEventListener("change", update);
  get("reset").addEventListener("click", () => loadParity(50));
  document.addEventListener("lab-inspect-parity", event => {
    loadParity(event.detail);
    document.getElementById("tab-allocation").click();
  });
  get("risk").addEventListener("click", () => {
    const tab = document.getElementById("tab-risk");
    tab.click();
    tab.focus();
  });
  loadParity(50);
})();
