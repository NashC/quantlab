"use strict";
const assert = require("node:assert/strict");
const {execFileSync} = require("node:child_process");
const {join} = require("node:path");
const {test} = require("node:test");
const {simulateMix} = require("../src/quantlab/dashboard/portfolio.js");
const {allocationRisk} = require("../src/quantlab/dashboard/allocation-risk.js");

function near(actual, expected, label, tolerance = 1e-11) {
  assert.ok(Number.isFinite(actual) && Math.abs(actual - expected) < tolerance,
    label + " " + actual + " vs " + expected);
}

test("January reset earns the old weights, charges both legs and sets the new dollar targets", () => {
  const data = {symbols:["BIL","SPY"], dates:["2020-12-31","2021-01-04","2021-12-31"],
    prices:[[100,100],[100,200],[100,100]]};
  const result = simulateMix(data, {frequency:"annual", cash:101, weights:[.5,.5], fee:100});
  const [entry, reset, finish] = result.ledger;
  near(entry.wealth, 100, "entry");
  near(entry.drawdown, 1/101, "entry cost vs starting cash");
  // $50 and $100 before reset. Sell $25.25 and buy $24.75 to leave $74.75 each.
  near(reset.wealth, 149.5, "reset");
  near(finish.wealth, 112.125, "last close");
  near(finish.fees, 1.5, "fees including entry");
  near(finish.turnover, 100/101 + 50/150, "turnover including entry");
  near(result.maxDrawdown, .25, "loss from post-fee peak");
  near(result.cagr, (112.125/101) ** (365.25/365) - 1, "calendar CAGR");
});

test("a hedge has negative risk share and a perfectly offset mix has undefined contributions", () => {
  const sample = {observations:4, covariance:[[4,-1],[-1,1]], asset_volatility:[2,1]};
  const risk = allocationRisk(sample, [.1,.9]);
  near(risk.portfolio_volatility, Math.sqrt(.67), "daily volatility");
  near(risk.variance_shares[0], -5/67, "hedge");
  near(risk.variance_shares[1], 72/67, "other");
  near(risk.diversification_ratio, 1.1/Math.sqrt(.67), "ratio");
  const offset = {...sample, covariance:[[1,-1],[-1,1]], asset_volatility:[1,1]};
  assert.deepEqual(allocationRisk(offset, [.5,.5]),
    {portfolio_volatility:0, diversification_ratio:null, variance_shares:null});
  assert.deepEqual(allocationRisk({observations:1}, [.5,.5]),
    {portfolio_volatility:null, diversification_ratio:null, variance_shares:null});
});

function reference() {
  const root = join(__dirname, ".."), env = process.env;
  const python = env.QUANTLAB_TEST_PYTHON ||
    join(env.UV_PROJECT_ENVIRONMENT || env.VIRTUAL_ENV || join(root, ".venv"), "bin/python");
  return JSON.parse(execFileSync(python, ["-B", join(__dirname, "browser/portfolio_reference.py")],
    {env:{...env, PYTHONPATH:join(root, "src")}, maxBuffer:8*1024*1024}));
}

test("each schedule reconciles to the Decimal ledger for every synthetic close", () => {
  const {data, cases} = reference();
  assert.deepEqual(data.symbols, ["BIL","EEM","EFA","GLD","IEF","IWM","QQQ","SPY","TLT","VNQ"]);
  assert.equal(cases.length, 4);
  for (const expected of cases) {
    const p = simulateMix(data, expected.settings);
    near(p.cagr, expected.cagr, p.frequency + " CAGR");
    near(p.maxDrawdown, expected.maxDrawdown, p.frequency + " depth");
    assert.equal(p.ledger.length, expected.ledger.length);
    expected.ledger.forEach(([date,wealth,drawdown,turnover,fees], i) => {
      const mark = p.ledger[i], prefix = p.frequency + " " + date;
      assert.equal(data.dates[i], date);
      near(mark.wealth, wealth, prefix + " wealth", 1e-7);
      near(mark.drawdown, drawdown, prefix + " depth");
      near(mark.turnover, turnover, prefix + " turnover");
      near(mark.fees, fees, prefix + " fees", 1e-8);
    });
  }
  checkSamples(data, cases[0].settings.weights);
});

// Form daily returns and the mix directly, independent of the Python sample masks
// and the dashboard's matrix-vector product. Stress depends on the prior close.
function checkSamples({prices, symbols, samples}, weights) {
  const spy = symbols.indexOf("SPY");
  let peak = 0;
  const full = [], stress = [], ordinary = [];
  for (let i=1; i<prices.length; i++) {
    const before = prices[i-1];
    peak = Math.max(peak, before[spy]);
    const row = prices[i].map((price,j) => price / before[j] - 1);
    full.push(row);
    (before[spy] <= .9 * peak ? stress : ordinary).push(row);
  }
  const sum = a => a.reduce((s,x) => s+x, 0);
  const dot = (a,b) => sum(a.map((x,i) => x * b[i]));
  const center = a => {
    const mean = sum(a) / a.length;
    return a.map(x => x - mean);
  };
  for (const [key, rows] of Object.entries({full, stress, ordinary, trailing:full.slice(-63)})) {
    const sample = samples[key];
    assert.ok(rows.length >= 2, key);
    assert.equal(sample.observations, rows.length);
    const series = symbols.map((_,i) => center(rows.map(r => r[i])));
    const mix = center(rows.map(row => dot(row, weights)));
    const sigma = a => Math.sqrt(dot(a,a)/(rows.length-1));
    const risk = allocationRisk(sample, weights);
    near(risk.portfolio_volatility, sigma(mix), key + " volatility");
    near(risk.diversification_ratio, dot(series.map(sigma),weights) / sigma(mix), key + " ratio");
    series.forEach((a,i) => {
      near(risk.variance_shares[i], weights[i] * dot(a,mix) / dot(mix,mix), key + " share " + symbols[i]);
      series.forEach((b,j) => {
        near(sample.correlation[i][j], dot(a,b) / Math.sqrt(dot(a,a)*dot(b,b)), key + " correlation");
      });
    });
  }
}
