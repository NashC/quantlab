"use strict";

// Float64 counterpart of quantlab.portfolio for the fixed synthetic panel.
// Use bisection so fee funding is independent of the Decimal solver.
function simulateMix(data, settings) {
  const {dates, prices, symbols} = data;
  const {weights, frequency, fee, cash} = settings;
  const months = {buy_and_hold:0, monthly:1, quarterly:3, annual:12};
  const sum = values => values.reduce((a,b) => a + b, 0);
  if (!Object.hasOwn(months, frequency) || !Number.isFinite(cash) || cash <= 0 ||
      !Number.isFinite(fee) || fee < 0 || fee >= 10000 ||
      weights.length !== symbols.length || weights.some(w => !Number.isFinite(w) || w < 0 || w > 1) ||
      Math.abs(sum(weights) - 1) > 1e-12) throw new Error("Invalid portfolio settings");

  const rate = fee / 10000;
  function period(day) {
    const size = months[frequency];
    if (!size) return 0;
    const month = 12 * Number(day.slice(0,4)) + Number(day.slice(5,7)) - 1;
    return Math.floor(month / size);
  }
  function reset(marked, gross) {
    const distance = x => sum(weights.map((w,i) => Math.abs(w * x - marked[i])));
    if (distance(gross) <= gross * 1e-14) return marked;
    // Net value plus costs is monotone in the net value for rates below one.
    let low = 0, high = gross;
    if (rate) {
      for (let i = 0; i < 60; i++) {
        const mid = (low + high) / 2;
        if (mid + rate * distance(mid) > gross) high = mid;
        else low = mid;
      }
    }
    return weights.map(w => w * high);
  }

  let peak = cash, maxDrawdown = 0, turnover = 0, fees = 0;
  let anchor = 0, balances = weights.map(() => 0);
  const ledger = dates.map((day,t) => {
    const marked = balances.map((amount,i) => amount * (prices[t][i] / prices[anchor][i]));
    const gross = t ? sum(marked) : cash;
    let wealth = gross;
    if (!t || period(day) !== period(dates[t-1])) {
      const target = t ? reset(marked, gross) : weights.map(w => w * cash / (1 + rate));
      const traded = sum(target.map((value,i) => Math.abs(value - marked[i])));
      wealth = sum(target);
      if (Math.abs(wealth + rate * traded - gross) > gross * 1e-12)
        throw new Error("Unfunded trade");
      if (traded) {
        anchor = t;
        balances = target;
        turnover += traded / gross;
        fees += rate * traded;
      }
    }
    if (!Number.isFinite(wealth) || wealth <= 0) throw new Error("Invalid portfolio balance");
    peak = Math.max(peak, wealth);
    const drawdown = 1 - wealth / peak;
    maxDrawdown = Math.max(maxDrawdown, drawdown);
    return {wealth, drawdown, turnover, fees};
  });
  const days = (Date.parse(dates.at(-1)) - Date.parse(dates[0])) / 86400000;
  const cagr = days ? (ledger.at(-1).wealth / cash) ** (365.25 / days) - 1 : null;
  return {...settings, ledger, cagr, maxDrawdown};
}

if (typeof module !== "undefined") module.exports = {simulateMix};
