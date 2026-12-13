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
  assert.deepEqual(result.ledger.map(mark => mark.action), ["entry","rebalance","hold"]);
  near(reset.gross, 150, "before trading");
  near(reset.traded, 50, "both legs");
  near(reset.sessionFees, .5, "reset fee");
  near(reset.sessionTurnover, 1/3, "reset turnover");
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

test("deepest loss uses latest peak, first worst low, and first recovery or an open end", () => {
  function loss(levels, fee=0) {
    const data = {symbols:["X"], prices:levels.map(n=>[n]),
      dates:levels.map((n,i) => "2024-01-0" + (i+2))};
    return simulateMix(data, {weights:[1], frequency:"buy_and_hold", cash:100, fee}).worst;
  }
  assert.equal(loss([100,101]), null);
  assert.deepEqual(loss([100,100,80,80,100,110]), {peak:1,trough:2,recovery:4});
  assert.deepEqual(loss([100,80,105,50,75]), {peak:2,trough:3,recovery:null});
  assert.deepEqual(loss([100,102],100), {peak:-1,trough:0,recovery:1});
});

test("floating-point cancellation cannot produce extreme risk estimates from a perfect hedge", () => {
  const a=.03, b=.97;
  const sample = {observations:10, covariance:[[b*b,-a*b],[-a*b,a*a]], asset_volatility:[b,a]};
  const risk = allocationRisk(sample, [a,b]);
  assert.equal(risk.variance_shares, null);
  assert.equal(risk.diversification_ratio, null);
  assert.ok(risk.portfolio_volatility == null || risk.portfolio_volatility === 0);
  const tiny = allocationRisk({observations:10, covariance:[[1e-24]], asset_volatility:[1e-12]}, [1]);
  near(tiny.portfolio_volatility, 1e-12, "tiny unhedged volatility", 1e-22);
  near(tiny.diversification_ratio, 1, "single exposure");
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
    expected.ledger.forEach(([date,wealth,drawdown,turnover,fees,action,gross,traded,cost,fraction], i) => {
      const mark = p.ledger[i], prefix = p.frequency + " " + date;
      assert.equal(data.dates[i], date);
      near(mark.wealth, wealth, prefix + " wealth", 1e-7);
      near(mark.drawdown, drawdown, prefix + " depth");
      near(mark.turnover, turnover, prefix + " turnover");
      near(mark.fees, fees, prefix + " fees", 1e-8);
      assert.equal(mark.action, action);
      near(mark.gross, gross, prefix + " pretrade", 1e-7);
      near(mark.traded, traded, prefix + " traded", 1e-7);
      near(mark.sessionFees, cost, prefix + " fee at close", 1e-8);
      near(mark.sessionTurnover, fraction, prefix + " turnover at close");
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
