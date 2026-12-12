// From a synced checkout: uv run --locked --offline node --test tests/dashboard_numerics.test.cjs
const assert = require('node:assert/strict');
const {execFileSync} = require('node:child_process');
const {existsSync, readFileSync} = require('node:fs');
const {join} = require('node:path');
const {test} = require('node:test');
const vm = require('node:vm');
const {accounting: hand} = require('./fixtures/dashboard-hand.cjs');

const root = join(__dirname, '..');
const portfolios = ['trend', 'buy_hold_spy', 'buy_hold_80_20'];
const source = name => readFileSync(join(root, 'src/quantlab/dashboard', name), 'utf8');

// The adapter converts ledger Decimal balances to floats. Allow a few rounding
// steps in the hand arithmetic, far below the $0.000001 acceptance tolerance.
function close(actual, expected, field) {
  assert.ok((typeof actual === 'number' || typeof actual === 'string' && actual.trim()) &&
    Math.abs(Number(actual) - expected) < 1e-12, field + ': ' + actual + ' vs ' + expected);
}

// Four zero returns, then two changes. Use the sum of squares identity for
// sample variance. Entry fees affect net growth and drawdown but do not count
// as a seventh daily return. The same identity holds with more flat days.
function volatility(first, second, n) {
  return Math.sqrt((first ** 2 + second ** 2 - (first + second) ** 2 / n) * 252 / (n - 1));
}

test('saved accounting view matches both passive controls, fees and full-run units', () => {
  const env = process.env;
  const python = env.QUANTLAB_TEST_PYTHON ||
    join(env.UV_PROJECT_ENVIRONMENT || env.VIRTUAL_ENV || join(root, '.venv'), 'bin/python');
  assert.ok(existsSync(python), 'Set QUANTLAB_TEST_PYTHON to the synced research Python or run python3.13 -I -B verify.py');
  const view = JSON.parse(execFileSync(python, ['-B', join(__dirname, 'fixtures/dashboard_input.py')], {
    cwd:root, env:{...env, PYTHONPATH:join(root, 'src')}, encoding:'utf8'
  }));
  assert.deepEqual(view.dates, hand.dates);
  assert.deepEqual(view.held, hand.held);
  assert.equal(view.decisions.length, 2);
  hand.trades.forEach((trade, i) => {
    const decision = view.decisions[i];
    assert.equal(decision.session, trade.session);
    assert.equal(decision.target, trade.target);
    for (const key of ['fees_usd','traded_usd','wealth_after_fees_usd']) close(decision[key], trade[key], key);
  });

  const {metrics} = view;
  close(metrics.starting_cash_usd, hand.cash, 'cash');
  assert.deepEqual(metrics.portfolios.map(p => p.portfolio), portfolios);
  const cagr = hand.wealth.map(w => (w[6] / hand.cash) ** (365.25 / 8) - 1);
  const depth = hand.losses.map(row => -Math.min(...row));
  assert.deepEqual(metrics.trend_exit_cycles,
    {completed_count:0, completed:[], open_exit_session:hand.dates[5]});

  // The rule holds SPY at five of seven closes, but earns SPY on five of
  // six intervals. The mix owns the same shares even after its weights drift.
  const mixAtSwitch = 80 / 102;
  const mixAtEnd = (80 * 190 / 196) / hand.wealth[2][6];
  const earned = [5/6, 1, (5 * .8 + mixAtSwitch) / 6];
  const weights = [[0, 5/7, 1], [1, 1, 1], [mixAtEnd, (5 * .8 + mixAtSwitch + mixAtEnd) / 7, .8]];
  for (const [p, summary] of metrics.portfolios.entries()) {
    const w = hand.wealth[p];
    for (const [i, date] of hand.dates.entries()) {
      close(view.wealth[p][i], w[i], date + ' balance');
      close(view.losses[p][i], hand.losses[p][i], date + ' signed drawdown');
    }
    const entryFee = 0.05;
    const switchFee = p === 0 ? hand.trades[1].fees_usd : 0;
    close(summary.fees_usd, entryFee + switchFee, 'fees');
    close(summary.turnover, 100 / hand.cash + (p === 0 ? hand.trades[1].traded_usd / 100 : 0), 'turnover');
    close(summary.net_growth, w[6] / hand.cash - 1, 'net return');
    close(summary.gross_growth, p === 0 ? 0.02 : w[6] / 100 - 1, 'gross return');
    close(summary.max_drawdown, depth[p], 'positive headline depth');
    close(summary.cagr, cagr[p], 'calendar CAGR');
    const first = w[5]/100 - 1, second = w[6]/w[5] - 1;
    close(summary.volatility_annualized, volatility(first, second, 6), 'annual volatility');
    close(summary.average_earned_spy_weight, earned[p], 'SPY exposure');
    assert.equal(summary.close_spy_weight_range.length, 3);
    weights[p].forEach((value, i) => close(summary.close_spy_weight_range[i], value, 'closing SPY weight'));
    // SPY has only two return levels. The regression slope is the difference
    // of conditional means (one down day vs five flat days) over the SPY move.
    close(summary.spy_beta, (second - first/5) / (-6/196), 'SPY beta');
    assert.equal(summary.drawdown_open_at_last_mark, p !== 0);
    assert.deepEqual(summary.recovery_sessions, [[hand.dates[6]], [], [hand.dates[5]]][p]);
    if (p) {
      const delta = metrics.trend_vs_controls[p-1];
      assert.equal(delta.control, portfolios[p]);
      close(delta.cagr_cost, cagr[p] - cagr[0], 'growth cost');
      close(delta.max_drawdown_relief, depth[p] - depth[0], 'relief');
    }
  }
});

test('cash and the $102 mix peak survive the switch, including two unrecovered declines', () => {
  const risk = {};
  vm.runInNewContext(source('risk.js'), risk);
  const spells = hand.losses.map(row => risk.underwater(row));
  const intervals = spells.map(path => Array.from(path, s => [s.peak, s.trough, s.end, s.open]));
  assert.deepEqual(intervals, [
    [[-1,5,6,false]],
    [[-1,6,6,true]],
    [[-1,0,5,false],[5,6,6,true]]
  ]);
  for (const [p, path] of spells.entries()) {
    for (const s of path) close(s.depth, hand.losses[p][s.trough], 'depth');
    assert.equal(risk.returnSample(hand.wealth[p], 5, 6, 2), null);
  }
  close(risk.returnSample(hand.wealth[0], 5, 6, 1).values[0], 0.02, 'one interval after switch');
});

function checkWindow(row, b, years, i) {
  const n = 252 * years;
  assert.equal(row.outcome, ['tied','behind','ahead'][i]);
  const rule = hand.wealth[0][4+i], passive = hand.wealth[b][4+i];
  const annual = balance => Math.expm1(Math.log(balance / 100) / years);
  close(row.strategy_annual_return, annual(rule), 'rule fraction');
  close(row.benchmark_annual_return, annual(passive), 'benchmark fraction');
  close(row.annual_return_gap, annual(rule) - annual(passive), 'fractional gap');
  close(row.relative_wealth_since_entry, rule / passive, 'wealth multiple');
  for (const [name,p] of [['strategy',0], ['benchmark',b]]) {
    const w = hand.wealth[p];
    const first = i ? w[5]/100 - 1 : 0, second = i===2 ? w[6]/w[5] - 1 : 0;
    const vol = volatility(first, second, n);
    close(row[name+'_volatility'], vol, 'annual volatility');
    const sharpe = row[name+'_sharpe_zero'], sortino = row[name+'_sortino_zero'];
    const annualMean = (first + second) / years;
    if (vol) close(sharpe, annualMean/vol, 'Sharpe');
    else assert.equal(sharpe, null);
    const downside = Math.hypot(Math.min(0,first), Math.min(0,second)) / Math.sqrt(years);
    if (downside) close(sortino, annualMean/downside, 'Sortino');
    else assert.equal(sortino, null);
  }
}

test('rolling CSV preserves ties, annualization and precision for both controls at 1Y, 3Y and 5Y', () => {
  // Exactly three 5Y windows. The shorter horizons include extra flat
  // windows and finish with the same tie, switch and final move.
  const wealth = hand.wealth.map(w => [...Array(5 * 252 + 3 - w.length).fill(100), ...w]);
  const dates = wealth[0].map((_, i) => 'close-' + i);
  const last = dates.length - 1;
  const metrics = {stage:'exploratory', data_kind:'synthetic', portfolios:portfolios.map(portfolio => ({portfolio}))};
  const baseline = {value:1};
  let output;
  const app = {
    dates, last, wealth, metrics, names:portfolios, data:{run:'hand'}, diag:null, decisions:[],
    sessionIndex:new Map(), tips:{}, rangeStart:()=>0, $:id=>id==='baseline' ? baseline : {},
    csv:(filename, [keys, ...rows]) => {
      output = {filename, rows:rows.map(row => Object.fromEntries(keys.map((k,i) => [k,row[i]])))};
    }
  };
  vm.runInNewContext(source('rolling.js') + '\n' + source('timeline.js'), app);
  const timeline = app.createTimeline();
  for (const b of [1,2]) {
    baseline.value = b;
    timeline.exportWindows();
    assert.equal(output.filename, 'rolling-' + portfolios[b]);
    let offset = 0;
    for (const years of [1,3,5]) {
      const n = 252 * years, count = dates.length - n;
      const a = app.rollingSeries(wealth[0], years).growth;
      const control = app.rollingSeries(wealth[b], years).growth;
      assert.equal(app.windowStats(a, control, 0, n-1), null);
      const stats = app.windowStats(a, control, 0, last);
      assert.deepEqual([stats.count, stats.wins, stats.ties, stats.median, stats.worst.i, stats.best.i],
        [count, 1, count-2, 0, last-1, last]);

      const rows = output.rows.slice(offset, offset + count);
      offset += count;
      assert.equal(rows.length, count);
      assert.equal(rows[0].start_close, dates[0]);
      assert.equal(rows[0].end_close, dates[n]);
      rows.slice(-3).forEach((row, i) => {
        const end = last - 2 + i;
        assert.equal(row.benchmark, portfolios[b]);
        assert.equal(row.sessions, n);
        assert.equal(row.start_close, dates[end-n]);
        assert.equal(row.end_close, dates[end]);
        checkWindow(row, b, years, i);
      });
    }
    assert.equal(output.rows.length, offset);
  }
});
