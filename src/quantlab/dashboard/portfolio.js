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
  let peakIndex = -1, worst = null;
  let anchor = 0, balances = weights.map(() => 0);
  const ledger = dates.map((day,t) => {
    const marked = balances.map((amount,i) => amount * (prices[t][i] / prices[anchor][i]));
    const gross = t ? sum(marked) : cash;
    const action = !t ? "entry" : period(day) !== period(dates[t-1]) ? "rebalance" : "hold";
    let wealth = gross, traded = 0;
    if (action !== "hold") {
      const target = t ? reset(marked, gross) : weights.map(w => w * cash / (1 + rate));
      traded = sum(target.map((value,i) => Math.abs(value - marked[i])));
      wealth = sum(target);
      if (Math.abs(wealth + rate * traded - gross) > gross * 1e-12)
        throw new Error("Unfunded trade");
      if (traded) {
        anchor = t;
        balances = target;
      }
    }
    if (!Number.isFinite(wealth) || wealth <= 0) throw new Error("Invalid portfolio balance");
    const sessionFees = rate * traded, sessionTurnover = traded / gross;
    fees += sessionFees;
    turnover += sessionTurnover;
    // The latest tied high precedes the first deepest loss. Index -1 is cash.
    if (wealth >= peak) {
      peak = wealth;
      peakIndex = t;
    }
    const drawdown = 1 - wealth / peak;
    if (drawdown > maxDrawdown) {
      maxDrawdown = drawdown;
      worst = {peak:peakIndex, trough:t, recovery:null};
    } else if (worst && worst.recovery === null && wealth >= peak) {
      worst.recovery = t;
    }
    return {wealth, drawdown, turnover, fees, action, gross, traded, sessionFees, sessionTurnover};
  });
  const days = (Date.parse(dates.at(-1)) - Date.parse(dates[0])) / 86400000;
  const cagr = days ? (ledger.at(-1).wealth / cash) ** (365.25 / days) - 1 : null;
  return {...settings, ledger, cagr, maxDrawdown, worst};
}

if (typeof module !== "undefined") module.exports = {simulateMix};
