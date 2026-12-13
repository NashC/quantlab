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
      assert.equal(path.split("L").length, dates.length);
      assert.doesNotMatch(path, /NaN|Infinity/);
      near(await value(loc('[data-readout="' + id + '"]')), expected, key + id);
    }
  }
  await activate("#compare-plot");
  assert.ok(Math.abs(Number(await slider.inputValue()) - dates.length / 2) < 5);
  await slider.press("End");
  assert.equal(await loc("#compare-date").innerText(), dates.at(-1));
  near(await value(loc('[data-readout="A"]')), +starting, "chart endpoint");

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
  await invalid("#weight-A-SPY", "33.33");
  await audit(page);
  await activate("#balance-A");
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
      near(row.cumulative_fees_usd, fees, date);
      near(row.cumulative_turnover, principal/cash, date);
    });
    const days = (Date.parse(dates.at(-1))-Date.parse(dates[0]))/86400000;
    result[id] = {wealth, drawdown, fees, turnover:principal/cash, cagr:(wealth/cash)**(365.25/days)-1};
  }
  return result;
}

module.exports = {portfolio};
