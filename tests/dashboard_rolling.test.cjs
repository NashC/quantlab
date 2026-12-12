// Run with node --test tests/dashboard_rolling.test.cjs. No browser or npm packages needed.
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const {test} = require('node:test');
const vm = require('node:vm');

const analytics = {};
vm.runInNewContext(readFileSync(join(__dirname, '../src/quantlab/dashboard/rolling.js'), 'utf8'), analytics);
const {rollingSeries, rollingGap, windowStats} = analytics;

function close(actual, expected) {
  assert.ok(Number.isFinite(actual) && Math.abs(actual - expected) < 1e-10, actual + ' vs ' + expected);
}

test('each annualized window uses N complete intervals, drops older moves and excludes future closes', () => {
  for (const years of [1, 3, 5]) {
    const n = years * 252;
    const balances = [100, ...Array(n).fill(120), 150, 75];
    const series = rollingSeries(balances, years);
    for (const row of Object.values(series)) {
      assert.equal(row.length, balances.length);
      assert.ok(row.slice(0, n).every(x => x === null));
    }
    close(series.growth[n], 1.2 ** (1 / years) - 1);
    close(series.growth[n+1], 1.25 ** (1 / years) - 1);
    close(series.growth[n+2], .625 ** (1 / years) - 1);
    assert.equal(series.sortino[n+1], null);
    assert.ok(series.sortino[n+2] < 0);
  }
});

test('zero-hurdle ratios use sample volatility and downside deviation over all sessions', () => {
  const balances = [100];
  for (let i=0; i<126; i++) balances.push(balances.at(-1)*1.02, balances.at(-1)*1.02*.99);
  const {sharpe, sortino, volatility} = rollingSeries(balances, 1);
  const stdev = .015 * Math.sqrt(252/251);
  close(volatility.at(-1), stdev * Math.sqrt(252));
  close(sharpe.at(-1), .005 / stdev * Math.sqrt(252));
  close(sortino.at(-1), .005 / Math.sqrt(.01**2/2) * Math.sqrt(252));
  const flat = rollingSeries(Array(253).fill(100), 1);
  close(flat.volatility.at(-1), 0);
  assert.equal(flat.sharpe.at(-1), null);
  assert.equal(flat.sortino.at(-1), null);
});

test('paired growth gaps skip incomplete windows and keep ties out of the win count', () => {
  const a = [null, 1, 2, 4, 4, 9], b = [0, 3, 2, 3, 2, null];
  const summary = windowStats(a, b, 0, 5);
  assert.equal(summary.count, 4);
  assert.equal(summary.wins, 2);
  assert.equal(summary.ties, 1);
  assert.equal(summary.median, .5);
  assert.equal(summary.worst.i, 1);
  assert.equal(summary.best.i, 4);
  assert.equal(windowStats(a,b,0,0), null);
});

test('proportional wealth paths tie despite rounding, without hiding small real differences', () => {
  const levels = Array.from({length:1500}, (_,i)=>100 + i*.02 + Math.sin(i));
  const scaled = levels.map(v=>v*.94731);
  for (const years of [1, 3, 5]) {
    const a = rollingSeries(levels,years).growth;
    const b = rollingSeries(scaled,years).growth;
    const summary = windowStats(a,b,0,a.length-1);
    assert.equal(summary.ties, levels.length-252*years);
    assert.equal(summary.wins, 0);
    assert.equal(summary.worst.gap, 0);
    assert.equal(summary.best.gap, 0);
    assert.equal(summary.median, 0);
  }
  assert.equal(rollingGap(null, .01), null);
  assert.ok(rollingGap(.1+1e-12, .1) > 0);
  assert.ok(rollingGap(.1-1e-12, .1) < 0);
});
