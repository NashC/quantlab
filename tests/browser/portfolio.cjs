"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");

function near(actual, expected, label) {
  assert.ok(actual != null && actual !== "" && Math.abs(Number(actual)-expected) < 1e-10 * Math.max(1,Math.abs(expected)),
    label + " " + actual + " vs " + expected);
}

async function portfolio(page, activate, audit) {
  const loc = s => page.locator(s);
  const data = JSON.parse(await loc("#portfolio-data").textContent());
  const {symbols, dates, samples} = data;
  const summary = (metric,id) => loc('[data-summary="' + metric + '"] [data-portfolio="' + id + '"]');
  const value = locator => locator.getAttribute("data-value");
  assert.match(await loc("body").innerText(), /synthetic/i);
  assert.equal(symbols.length, 10);
  await audit(page);
  const starting = await value(summary("wealth","A"));
  const slider = loc("#compare-session");
  await slider.press("Home");
  const entry = 10000 / 1.0005;
  for (const [key, expected] of Object.entries({drawdown:1-entry/10000, turnover:entry/10000,
      fees:entry*.0005, wealth:entry})) {
    const trigger = '#comparison button[data-metric="' + key + '"]';
    await activate(trigger);
    assert.equal(await loc(trigger).getAttribute("aria-pressed"), "true");
    assert.equal(await loc("#compare-date").innerText(), dates[0]);
    for (const id of ["A","B"]) {
      const path = await loc('#compare-plot [data-series="' + id + '"]').getAttribute("d");
      const cumulative = key === "turnover" || key === "fees";
      assert.equal(path.split(cumulative ? "H" : "L").length, dates.length);
      if (cumulative) assert.equal(path.split("V").length, dates.length);
      assert.doesNotMatch(path, /NaN|Infinity/);
      near(await value(loc('[data-readout="' + id + '"]')), expected, key + id);
    }
  }
  await activate('[data-metric="fees"]');
  assert.ok(await loc("#prev-trade").isDisabled());
  await activate("#next-trade");
  assert.equal(await loc("#compare-date").innerText(), "2022-04-01");
  assert.match(await loc('[data-trade="A"]').innerText(), /Reset.*traded/);
  assert.match(await loc('[data-trade="B"]').innerText(), /No trade/);
  await activate("#prev-trade");
  assert.equal(await loc("#compare-date").innerText(), dates[0]);
  await activate('[data-metric="wealth"]');
  await activate("#compare-plot");
  assert.ok(Math.abs(Number(await slider.inputValue()) - dates.length / 2) < 5);
  await slider.press("End");
  assert.equal(await loc("#compare-date").innerText(), dates.at(-1));
  near(await value(loc('[data-readout="A"]')), +starting, "chart endpoint");

  assert.ok(await loc('[data-summary="wealth"] td:last-child').isVisible());
  await activate('[data-metric="drawdown"]');
  for (const id of ["A","B"]) {
    const selector = '.cmp-loss [aria-label="Portfolio ' + id + ' maximum drawdown"] button';
    await activate(selector + ':has-text("Trough")');
    near(await value(loc('[data-readout="' + id + '"]')), +await value(summary("drawdown",id)), "worst loss");
    for (const point of ["Peak","Recovery"]) {
      await activate(selector + ':has-text("' + point + '")');
      near(await value(loc('[data-readout="' + id + '"]')), 0, point);
    }
  }
  await audit(page);
  for (const key of ["full","stress","ordinary","trailing"]) {
    await loc("#riskSample").selectOption(key);
    const sample = samples[key];
    assert.equal(await loc("#riskCount").innerText(), sample.observations + " returns");
    const cells = await loc("#correlationMatrix tbody td").evaluateAll(nodes => nodes.map(el =>
      [el.dataset.row, el.dataset.col, el.innerText]));
    assert.equal(cells.length, 100);
    for (const [row,col,text] of cells)
      assert.equal(text, sample.correlation[symbols.indexOf(row)][symbols.indexOf(col)].toFixed(2).replace("-0.00", "0.00"));
    for (const i of [0,1]) {
      const shares = await loc('#riskContributions td[data-side="' + i + '"]').evaluateAll(
        nodes => nodes.map(el => +el.dataset.value));
      const targets = await loc('#riskContributions td[data-target="' + i + '"]').evaluateAll(
        nodes => nodes.map(el => +el.dataset.value));
      assert.deepEqual(targets, symbols.map(s => i ? .1 : ({SPY:.6, BIL:.4}[s] ?? 0)));
      assert.equal(shares.length, 10);
      near(shares.reduce((x,y) => x+y,0), 1, key + " shares");
    }
  }
  const risk = loc("#riskSummary");
  const before = await risk.innerText();
  await loc("#schedule-A").selectOption("monthly");
  assert.notEqual(await value(summary("wealth","A")), starting);
  await loc("#fee").fill("0");
  for (const id of ["A","B"]) near(await value(summary("fees",id)), 0, "free trades");
  assert.equal(await loc("#riskSample").inputValue(), "trailing");
  assert.equal(await risk.innerText(), before, "constant-weight risk excludes actual trades and costs");

  async function invalid(selector, input) {
    await loc(selector).fill(input);
    assert.ok(await loc("#validation").isVisible());
    assert.ok((await loc("#validation").innerText()).trim());
    assert.ok(await loc("#comparison").isHidden());
    assert.ok(await loc("#allocationRisk").isHidden());
    assert.ok(await loc("#download").isDisabled());
  }
  await invalid("#fee", "100.01");
  await loc("#fee").fill("12.34");
  await invalid("#weight-A-SPY", "");
  await invalid("#weight-A-SPY", "60.001");
  await invalid("#weight-A-SPY", "60.000000000000001");
  await invalid("#fee", "5.0000000000000001");
  await loc("#fee").fill("12.34");
  await invalid("#weight-A-SPY", "33.33");
  await audit(page);
  assert.ok(await loc("#copy").isDisabled());
  await activate("#balance-A");
  assert.ok(await loc("#copy").isEnabled());
  near(await loc("#weight-A-BIL").inputValue(), 66.67, "balance into BIL");
  await invalid("#weight-A-QQQ", "75");
  assert.equal(await loc("#balance-A").count(), 0, "do not offer negative BIL");
  await loc("#weight-A-QQQ").fill("0");
  await loc("#schedule-A").selectOption("buy_and_hold");
  await activate("#copy");
  assert.equal(await loc("#preset-B").inputValue(), "custom");
  assert.equal(await loc("#schedule-B").inputValue(), "buy_and_hold");
  assert.equal(await value(summary("wealth","A")), await value(summary("wealth","B")));
  await loc("#preset-B").selectOption("equity");
  await loc("#schedule-B").selectOption("annual");
  assert.ok(await loc("#comparison").isVisible());
  near(await value(loc('#riskContributions tr[data-symbol="SPY"] td[data-side="1"]')), 1, "all SPY");
  near(await value(loc('#riskSummary [data-side="1"] [data-metric="diversification_ratio"]')), 1, "one asset");
  await audit(page);
  const [download] = await Promise.all([page.waitForEvent("download"), activate("#download")]);
  assert.equal(download.suggestedFilename(), "quantlab-synthetic-portfolios.csv");
  const text = fs.readFileSync(await download.path(), "utf8");
  const final = exported(data, text);
  for (const [id, expected] of Object.entries(final))
    for (const [metric, number] of Object.entries(expected))
      near(await value(summary(metric,id)), number, id + " " + metric);
  await loc("#schedule-A").selectOption("monthly");
  const [monthly] = await Promise.all([page.waitForEvent("download"), activate("#download")]);
  checkRebalances(data, fs.readFileSync(await monthly.path(), "utf8"));
  await activate("#reset");
  assert.equal(await value(summary("wealth","A")), starting);
  assert.equal(await loc("#schedule-A").inputValue(), "quarterly");
  assert.equal(await loc("#preset-B").inputValue(), "equal");
  await audit(page);
}

// A is left to drift and B holds only SPY. Each ledger can be rebuilt directly
// from its initial fractional shares, regardless of B's annual reset dates.
function exported({dates, prices, symbols, snapshot_sha256}, text) {
  const [keys,...lines] = text.trimEnd().split(/\r?\n/).map(line => line.split(","));
  assert.equal(lines.length, 2 * dates.length);
  const result = {};
  const cash = 10000, principal = cash / 1.001234, fees = cash-principal;
  for (const [i,id] of ["A","B"].entries()) {
    const weights = symbols.map(s => (id === "A" ? {SPY:.3333,BIL:.6667} : {SPY:1})[s] ?? 0);
    let peak = cash, wealth, drawdown = 0;
    dates.forEach((date,t) => {
      const cells = lines[i*dates.length+t];
      assert.equal(cells.length, keys.length);
      const row = Object.fromEntries(keys.map((k,j) => [k,cells[j]]));
      assert.equal(row.data_kind, "synthetic");
      assert.equal(row.snapshot_sha256, snapshot_sha256);
      assert.equal(row.portfolio, id);
      assert.equal(row.session, date);
      assert.equal(row.frequency, i ? "annual" : "buy_and_hold");
      near(row.starting_cash_usd, cash, "cash");
      near(row.fee_bps, 12.34, "fee rate");
      symbols.forEach((s,j) => near(row["weight_" + s], weights[j], s));
      wealth = weights.reduce((v,w,j) => v + w*principal*prices[t][j]/prices[0][j], 0);
      peak = Math.max(peak, wealth);
      drawdown = Math.max(drawdown, 1-wealth/peak);
      near(row.wealth_usd, wealth, date);
      near(row.drawdown, 1-wealth/peak, date);
      const january = t && dates[t-1].slice(0,4) !== date.slice(0,4);
      assert.equal(row.action, !t ? "entry" : i && january ? "rebalance" : "hold");
      near(row.pretrade_wealth_usd, t ? wealth : cash, date);
      near(row.traded_usd, t ? 0 : principal, date);
      near(row.session_fees_usd, t ? 0 : fees, date);
      near(row.session_turnover, t ? 0 : principal/cash, date);
      near(row.cumulative_fees_usd, fees, date);
      near(row.cumulative_turnover, principal/cash, date);
    });
    const days = (Date.parse(dates.at(-1))-Date.parse(dates[0]))/86400000;
    result[id] = {wealth, drawdown, fees, turnover:principal/cash, cagr:(wealth/cash)**(365.25/days)-1};
  }
  return result;
}

// For two assets and one seller, the sale is the initial excess plus the
// seller's weight times fees. The purchase is the sale less fees. This gives
// a closed form for fees independent of both production solvers.
function checkRebalances({dates,prices,symbols}, text) {
  const [header,...rows] = text.trimEnd().split(/\r?\n/).map(line => line.split(","));
  const rate = .001234, w = .3333, cash = 10000;
  const spy = symbols.indexOf("SPY"), bil = symbols.indexOf("BIL");
  let shares, bills, fees = 0, turnover = 0, resets = 0;
  dates.forEach((day,i) => {
    const row = Object.fromEntries(header.map((key,j) => [key, rows[i][j]]));
    const a = prices[i][spy], b = prices[i][bil];
    const gross = i ? shares*a + bills*b : cash;
    const reset = i && day.slice(0,7) !== dates[i-1].slice(0,7);
    const action = !i ? "entry" : reset ? "rebalance" : "hold";
    let traded = 0;
    if (!i) traded = cash / (1+rate);
    if (reset) {
      const excess = shares*a - w*gross;
      const seller = excess > 0 ? w : 1-w;
      traded = 2*Math.abs(excess) / (1-rate*(2*seller-1));
      resets++;
    }
    const net = gross - rate*traded;
    if (action !== "hold") {
      shares = net*w/a;
      bills = net*(1-w)/b;
    }
    fees += rate*traded;
    turnover += traded/gross;
    assert.equal(row.session, day);
    assert.equal(row.frequency, "monthly");
    assert.equal(row.action, action);
    near(row.pretrade_wealth_usd, gross, day);
    near(row.traded_usd, traded, day);
    near(row.session_fees_usd, rate*traded, day);
    near(row.session_turnover, traded/gross, day);
    near(row.wealth_usd, net, day);
    near(row.cumulative_fees_usd, fees, day);
    near(row.cumulative_turnover, turnover, day);
  });
  assert.equal(resets, 35);
}

module.exports = {portfolio};
