// Both paths use the same sessions and value scale. The chart cursor never
// changes the horizon used in the full-period table.
(() => {
  "use strict";
  const dollars = new Intl.NumberFormat("en-US", {style:"currency", currency:"USD"});
  const percent = value => (value * 100).toFixed(2) + "%";
  const metrics = {
    wealth: ["Wealth", "Ending wealth", dollars.format, "Closing value after transaction costs."],
    drawdown: ["Drawdown", "Max drawdown", percent, "Loss from the highest wealth so far, including starting cash. Deeper losses appear lower."],
    turnover: ["Turnover", "Total turnover", percent, "Cumulative purchases and sales, each divided by wealth before that trade. Includes entry."],
    fees: ["Fees", "Transaction costs", dollars.format, "Cumulative costs on all purchases and sales, including entry."]
  };
  const ids = ["A", "B"];

  function summary(portfolios) {
    const rows = ["wealth", "cagr", "drawdown", "turnover", "fees"].map(key => {
      const [,label,format] = key === "cagr" ? [null, "CAGR", percent] : metrics[key];
      const values = portfolios.map(p => {
        if (key === "cagr") return p.cagr;
        if (key === "drawdown") return p.maxDrawdown;
        return p.ledger.at(-1)[key];
      });
      const cells = values.map((v,i) =>
        `<td data-portfolio="${ids[i]}" data-value="${v ?? ""}">${v == null ? "—" : format(v)}</td>`);
      const gap = values[0] - values[1];
      // Round insignificant differences to unsigned zero in the display.
      const rounded = Math.abs(gap) < (format === percent ? .00005 : .005) ? 0 : gap;
      const diff = values.includes(null) ? "—" : format === percent ?
        (rounded * 100).toFixed(2) + " pp" : format(rounded);
      return `<tr data-summary="${key}"><th scope="row">${label}</th>${cells.join("")}<td>${diff}</td></tr>`;
    });
    return `<article class="cmp-summary"><h2>Full period</h2>
      <table aria-label="Full-period portfolio comparison">
        <thead><tr><th scope="col">Measure</th>
          ${ids.map(id => `<th scope="col"><span class="cmp-key" data-id="${id}">Portfolio ${id}</span></th>`).join("")}
          <th scope="col">A − B</th></tr></thead>
        <tbody>${rows.join("")}</tbody>
      </table>
      <p class="sub">CAGR is compound annual growth after fees. Turnover and costs include entry.
        <span class="cmp-diff">Differences use unrounded values. Rate differences are in percentage points (pp).</span></p></article>`;
  }

  function drawdownDates(portfolios, dates) {
    const point = (label, i) => {
      if (i === null) return "<span>Unrecovered</span>";
      if (i === -1) return "<span>Initial cash</span>";
      return `<button data-close="${i}">${label} <time>${dates[i]}</time></button>`;
    };
    return portfolios.map(({name, worst}, j) => {
      const links = worst ? [point("Peak", worst.peak), point("Trough", worst.trough),
        point("Recovery", worst.recovery)].join("") : "<span>No drawdown</span>";
      return `<div role="group" aria-label="${name} maximum drawdown">
        <b class="cmp-key" data-id="${ids[j]}">${name}</b>${links}</div>`;
    }).join("");
  }

  function scale(key, portfolios) {
    const values = portfolios.flatMap(p => p.ledger.map(mark => mark[key]));
    const low = key === "wealth" ? Math.min(...values, ...portfolios.map(p => p.cash)) : 0;
    const high = Math.max(...values);
    const step = (high - low || high || 1) / 4;
    const unit = 10 ** Math.floor(Math.log10(step));
    const tick = unit * [1, 2, 2.5, 5, 10].find(m => m * unit >= step);
    const start = Math.max(0, Math.floor(low / tick));
    const count = Math.max(1, Math.ceil(high / tick) - start);
    const y = value => {
      const fraction = (value / tick - start) / count;
      return key === "drawdown" ? fraction : 1 - fraction;
    };
    const isRate = metrics[key][2] === percent;
    const precision = Math.max(0, Math.ceil(-Math.log10(tick * (isRate ? 100 : 1)))) + 1;
    const label = new Intl.NumberFormat("en-US", {
      style:isRate ? "percent" : "currency", currency:"USD",
      minimumFractionDigits:0, maximumFractionDigits:Math.min(precision, 6)
    });
    const ticks = Array.from({length:count + 1}, (_,i) => {
      const value = (start + i) * tick;
      return `<div class="cmp-tick" style="top:${y(value) * 100}%"><span>${label.format(value)}</span></div>`;
    });
    return {y, grid:ticks.join("")};
  }

  window.renderComparison = function(root, data, portfolios) {
    const find = selector => root.querySelector(selector);
    const dates = data.dates;
    const last = dates.length - 1;
    let key = find("button[aria-pressed=true]")?.dataset.metric ?? "wealth";
    let index = Math.min(last, find("#compare-session")?.valueAsNumber ?? last);
    root.innerHTML = `<article class="cmp-chart">
      <div class="cmp-head"><h2>Performance</h2>
        <div role="group" aria-label="Chart measure" class="switch">
          ${Object.entries(metrics).map(([k,[label]]) =>
            `<button type="button" data-metric="${k}">${label}</button>`).join("")}
        </div>
      </div>
      <div class="cmp-values">
        ${ids.map(id => `<div><span class="cmp-key" data-id="${id}">Portfolio ${id}</span>
          <strong data-readout="${id}"></strong></div>`).join("")}
        <time id="compare-date"></time>
      </div>
      <div class="cmp-frame">
        <div class="cmp-grid"></div>
        <svg id="compare-plot" viewBox="0 0 1000 300" preserveAspectRatio="none" role="img">
          ${ids.map(id => `<path data-series="${id}" vector-effect="non-scaling-stroke"/>`).join("")}
        </svg>
        <div class="cmp-cursor"><i></i><i></i></div>
      </div>
      <div class="cmp-dates"></div>
      <input type="range" id="compare-session" aria-label="Inspect session" min="0" max="${last}" step="1">
      <p class="sub"></p>
      <div class="cmp-loss" hidden>
        <b>Maximum drawdown dates</b>${drawdownDates(portfolios, dates)}
      </div>
      <div class="cmp-trades" hidden>
        <div><button id="prev-trade">← Previous trade</button><button id="next-trade">Next trade →</button></div>
        ${ids.map(id => `<div><b class="cmp-key" data-id="${id}">Portfolio ${id}</b><span data-trade="${id}"></span></div>`).join("")}
      </div>
    </article>${summary(portfolios)}`;

    const plot = find("#compare-plot");
    const slider = find("#compare-session");
    const cursor = find(".cmp-cursor");
    const readouts = ids.map(id => find(`[data-readout="${id}"]`));
    const buttons = root.querySelectorAll("button[data-metric]");
    const x = i => i / (last || 1);
    const trades = dates.map((_,i) => i).filter(i => portfolios.some(p => p.ledger[i].traded > 0));
    const previous = find("#prev-trade"), next = find("#next-trade");
    const activity = ids.map(id => find(`[data-trade="${id}"]`));
    const cumulative = () => key === "fees" || key === "turnover";
    let y;

    function inspect(i) {
      index = i;
      slider.value = i;
      find("#compare-date").textContent = dates[i];
      cursor.style.left = x(i) * 100 + "%";
      portfolios.forEach((p,j) => {
        const value = p.ledger[i][key];
        readouts[j].textContent = metrics[key][2](value);
        readouts[j].dataset.value = value;
        cursor.children[j].style.top = y(value) * 100 + "%";
      });
      if (cumulative()) {
        previous.disabled = i <= trades[0];
        next.disabled = i >= trades.at(-1);
        portfolios.forEach((p,j) => {
          const mark = p.ledger[i];
          const action = {entry:"Entry", rebalance:"Reset", hold:"Hold"}[mark.action];
          activity[j].textContent = mark.traded ?
            action + " · " + dollars.format(mark.traded) + " traded · " + dollars.format(mark.sessionFees) + " fees" :
            action + " · No trade";
        });
      }
      slider.setAttribute("aria-valuetext", dates[i] + ", " + metrics[key][0] + ", " +
        readouts.map((el,j) => "Portfolio " + ids[j] + " " + el.textContent).join(", "));
    }

    function draw(metric) {
      key = metric;
      find(".cmp-loss").hidden = key !== "drawdown";
      find(".cmp-trades").hidden = !cumulative();
      const axis = scale(key, portfolios);
      y = axis.y;
      find(".cmp-grid").innerHTML = axis.grid;
      find(".cmp-chart .sub").textContent = metrics[key][3];
      plot.setAttribute("aria-label", metrics[key][0] + " by session for portfolios A and B. Use the slider for values.");
      buttons.forEach(b => b.setAttribute("aria-pressed", b.dataset.metric === key));
      portfolios.forEach((p,j) => {
        const path = p.ledger.map((mark,i) => {
          const left = (x(i) * 1000).toFixed(2), top = (y(mark[key]) * 300).toFixed(2);
          // Trading costs jump at the execution close, never between closes.
          if (i && cumulative()) return "H" + left + "V" + top;
          return (i ? "L" : "M") + left + " " + top;
        });
        plot.children[j].setAttribute("d", path.join(""));
      });
      inspect(index);
    }
    for (const i of new Set([0, Math.round(last / 2), last])) {
      const span = document.createElement("span");
      span.textContent = dates[i];
      find(".cmp-dates").append(span);
    }
    buttons.forEach(b => b.onclick = () => draw(b.dataset.metric));
    slider.oninput = () => inspect(slider.valueAsNumber);
    previous.onclick = () => inspect(trades.findLast(i => i < index));
    next.onclick = () => inspect(trades.find(i => i > index));
    for (const button of root.querySelectorAll("[data-close]")) {
      button.onclick = () => inspect(Number(button.dataset.close));
    }
    plot.onpointerdown = plot.onpointermove = e => {
      if (e.type === "pointerdown") plot.setPointerCapture(e.pointerId);
      const rect = plot.getBoundingClientRect();
      const i = Math.round((e.clientX - rect.left) / rect.width * last);
      inspect(Math.max(0, Math.min(last, i)));
    };
    draw(key);
  };
})();
