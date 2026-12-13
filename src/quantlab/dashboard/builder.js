;(function () {
  "use strict";
  const get = id => document.getElementById(id);
  const data = JSON.parse(get("portfolio-data").textContent);
  const {symbols, dates} = data;
  const sides = ["A", "B"];
  const presets = {
    balanced:{SPY:60, BIL:40},
    equal:Object.fromEntries(symbols.map(symbol => [symbol,10])),
    equity:{SPY:100}
  };
  const weight = (side,symbol) => get("weight-" + side + "-" + symbol);
  const cell = (label, draw) => "<span>" + label + "</span>" + sides.map(draw).join("");
  const field = (id, label) => 'id="' + id + '" aria-label="' + label + '"';
  get("mixes").innerHTML =
    cell("ETF mix", s => '<b class="side-' + s + '">Portfolio ' + s + '</b>') +
    cell("Preset", s => '<select ' + field("preset-"+s, "Portfolio "+s+" preset") + '>' +
      '<option value="balanced">60/40</option><option value="equal">Equal</option>' +
      '<option value="equity">SPY only</option><option value="custom" disabled>Custom</option></select>') +
    cell("Schedule", s => '<select ' + field("schedule-"+s, "Portfolio "+s+" rebalancing schedule") + '>' +
      '<option value="buy_and_hold">Buy &amp; hold</option><option value="monthly">Monthly</option>' +
      '<option value="quarterly">Quarterly</option><option value="annual">Annual</option></select>') +
    symbols.map(symbol => cell('<b>'+symbol+'</b>', s =>
      '<span class="number side-'+s+'"><input type="number" required min="0" max="100" step=".01" inputmode="decimal" ' +
      field("weight-"+s+"-"+symbol, "Portfolio "+s+" "+symbol+" weight in percent") + '>%</span>')).join("") +
    cell("Total", s => '<strong id="total-'+s+'"></strong>');

  const fmt = new Intl.DateTimeFormat("en-US",{month:"short", day:"numeric", year:"numeric", timeZone:"UTC"});
  get("horizon").textContent = fmt.format(new Date(dates[0])) + " – " + fmt.format(new Date(dates.at(-1))) +
    " · " + dates.length + " sessions · Invented ETF prices";
  get("identity").textContent = data.snapshot_sha256;

  function preset(s, key) {
    get("preset-"+s).value = key;
    for (const symbol of symbols) weight(s,symbol).value = presets[key][symbol] ?? 0;
  }

  // Integer hundredths of a percent keep 33.33 + 33.33 + 33.34 exact.
  function units(input) {
    // Validate the entered text before conversion can round away extra digits.
    if (!input.validity.valid || !/^(?:\d+|\d*\.\d{1,2})$/.test(input.value)) return null;
    const [whole, fraction = ""] = input.value.split(".");
    return Number(whole) * 100 + Number(fraction.padEnd(2, "0"));
  }

  let portfolios;
  function update() {
    portfolios = null;
    const messages = [];
    get("balance-options").replaceChildren();
    const fee = units(get("fee"));
    const settings = sides.map(s => {
      const amounts = symbols.map(symbol => {
        const input = weight(s,symbol);
        const value = units(input);
        input.setAttribute("aria-invalid", value === null);
        input.parentElement.style.setProperty("--pct", (value ?? 0)/100+"%");
        return value;
      });
      const total = amounts.includes(null) ? null : amounts.reduce((a,b) => a+b, 0);
      const output = get("total-"+s);
      output.textContent = total === null ? "—" : total/100+"%";
      output.classList.toggle("bad", total !== 10000);
      if (s === "A") get("copy").disabled = total !== 10000;
      if (total === null) messages.push(s + " needs weights from 0 to 100 with up to two decimals.");
      else if (total !== 10000) {
        messages.push(s + " needs " + Math.abs(10000-total)/100 +
          (Math.abs(10000-total) === 100 ? " percentage point " : " percentage points ") +
          (total < 10000 ? "more." : "less."));
        // Offer an explicit edit only if this one sleeve can absorb the gap.
        const residual = 10000 - total + amounts[symbols.indexOf("BIL")];
        if (residual >= 0) {
          const button = document.createElement("button");
          button.className = "btn";
          button.id = "balance-" + s;
          button.textContent = "Set " + s + " BIL to " + residual/100 + "%";
          button.onclick = () => {
            const input = weight(s, "BIL");
            input.value = residual/100;
            input.dispatchEvent(new Event("input"));
            input.focus();
          };
          get("balance-options").append(button);
        }
      }
      return {name:"Portfolio "+s, weights:amounts.map(n => n/10000),
        frequency:get("schedule-"+s).value, fee:fee/100, cash:10000};
    });
    get("fee").setAttribute("aria-invalid", fee === null);
    if (fee === null) messages.push("Enter 0 to 100 bps with up to two decimals.");
    get("validation").textContent = messages.join(" ");
    get("download").disabled = true;
    get("jump").hidden = true;
    const comparison = get("comparison"), risk = get("allocationRisk");
    comparison.hidden = risk.hidden = messages.length > 0;
    if (messages.length) return;
    try {
      const next = settings.map(config => simulateMix(data, config));
      renderComparison(comparison, data, next);
      renderAllocationRisk(risk, data, next);
      portfolios = next;
      get("download").disabled = false;
      get("jump").hidden = false;
    } catch (error) {
      comparison.hidden = risk.hidden = true;
      get("validation").textContent = "Calculation failed. Check the inputs or reset both portfolios.";
      throw error;
    }
  }

  function reset() {
    preset("A", "balanced");
    preset("B", "equal");
    get("schedule-A").value = "quarterly";
    get("schedule-B").value = "buy_and_hold";
    get("fee").value = 5;
    update();
  }

  for (const s of sides) {
    get("preset-"+s).onchange = event => {
      preset(s, event.target.value);
      update();
    };
    get("schedule-"+s).onchange = update;
    for (const symbol of symbols) weight(s,symbol).oninput = () => {
      get("preset-"+s).value = "custom";
      update();
    };
  }
  get("fee").oninput = update;
  get("reset").onclick = reset;
  get("copy").onclick = () => {
    for (const symbol of symbols) weight("B",symbol).value = weight("A",symbol).value;
    get("preset-B").value = get("preset-A").value;
    get("schedule-B").value = get("schedule-A").value;
    update();
  };
  get("theme").onclick = () => document.documentElement.classList.toggle("dark");
  get("download").onclick = () => {
    if (!portfolios) return;
    const rows = [["data_kind","snapshot_sha256","portfolio","session","frequency","starting_cash_usd",
      "fee_bps","wealth_usd","drawdown","cumulative_turnover","cumulative_fees_usd",
      ...symbols.map(s => "weight_"+s),
      "action","pretrade_wealth_usd","traded_usd","session_fees_usd","session_turnover"]];
    portfolios.forEach((p,i) => p.ledger.forEach((m,t) => {
      rows.push(["synthetic",data.snapshot_sha256,sides[i],dates[t],p.frequency,p.cash,p.fee,
        m.wealth,m.drawdown,m.turnover,m.fees,...p.weights,
        m.action,m.gross,m.traded,m.sessionFees,m.sessionTurnover]);
    }));
    const file = new Blob([rows.map(row => row.join(",")).join("\n")+"\n"], {type:"text/csv"});
    const link = document.createElement("a");
    link.download = "quantlab-synthetic-portfolios.csv";
    link.href = URL.createObjectURL(file);
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  };
  reset();
})();
