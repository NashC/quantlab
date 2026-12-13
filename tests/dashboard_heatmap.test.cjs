const {test} = require('node:test');
const assert = require('node:assert/strict');
const {join} = require('node:path');
const {readFileSync} = require('node:fs');
const vm = require('node:vm');

const dashboard = {};
for (const file of ['rolling.js', 'heatmap.js']) {
  vm.runInNewContext(readFileSync(join(__dirname, '..', 'src/quantlab/dashboard', file), 'utf8'), dashboard);
}
const {rollingMonths, rollingSeries} = dashboard;

test('a broken interval blanks only the rolling windows that contain it', () => {
  const dates = sessions(520);
  const balances = dates.map((_, i) => 100 + i);
  const result = rollingSeries(balances, 1, [1, 260]);
  for (const series of [result.growth,result.volatility,result.sharpe]) {
    assert.equal(series[252], null);
    assert.ok(Number.isFinite(series[253]));
    assert.ok(Number.isFinite(series[259]));
    assert.equal(series[260], null);
    assert.equal(series[511], null);
    assert.ok(Number.isFinite(series[512]));
  }
  const months = rollingMonths(dates,result.growth,result.growth,1,[]);
  for (const [,row] of months) for (const cell of row.filter(Boolean)) {
    assert.equal(cell.gap, result.growth[cell.end]===null ? null : 0);
  }
});

function sessions(count) {
  return Array.from({length:count}, (_, i) => new Date(Date.UTC(2020, 0, i + 1)).toISOString().slice(0,10));
}

test('month cells select the last saved close and the same 252, 756 and 1260 intervals as Timeline', () => {
  // Different starting balances at each lookback prevent accidentally using
  // initial cash or a fixed start. The penultimate close has a large jump.
  const dates = sessions(1300);
  const rule = dates.map(() => 100);
  const spy = [...rule], mix = [...rule];
  const end = dates.length - 1;
  const month = dates[end].slice(0,7);
  rule[end-1] = 200;
  rule[end] = 121;
  spy[end] = 144;
  mix[end] = 81;
  for (const years of [1,3,5]) {
    const start = end - years*252;
    rule[start] = 100 + years;
    for (const control of [spy,mix]) {
      const rows = rollingMonths(dates, rollingSeries(rule,years).growth,
        rollingSeries(control,years).growth, years, [month]);
      const cell = rows[0][1][Number(month.slice(-2))-1];
      assert.equal(cell.end, end);
      assert.equal(cell.start, start);
      assert.equal(cell.partial, true);
      const gap = Math.exp(Math.log(121/(100+years))/years) - Math.exp(Math.log(control[end]/100)/years);
      assert.ok(Math.abs(cell.gap-gap) < 1e-14);
      for (const [,cells] of rows) {
        for (const item of cells.filter(Boolean)) {
          assert.equal(item.partial, item.month===month);
          assert.equal(item.end, dates.findLastIndex(day => day.startsWith(item.month)));
          assert.equal(item.gap===null, item.end < 252*years);
        }
      }
    }
  }
});

test('blank months, incomplete windows and missing month-end values stay distinct from ties', () => {
  const dates = [...sessions(252), '2020-12-31','2021-01-04','2021-01-05','2021-03-17'];
  const strategy = dates.map(() => 0.02);
  const control = [...strategy];
  control[252] += Number.EPSILON;
  control[254] = null;
  strategy[255] = 0.01;
  const [[year,newer],[prior,older]] = rollingMonths(dates, strategy, control, 1, ['2021-01','2021-03']);
  assert.deepEqual([year,prior], ['2021','2020']);
  assert.equal(older.length, 12);
  assert.equal(older[8].gap, null);
  assert.equal(older[11].gap, 0);
  assert.equal(older[11].start, 0);
  assert.equal(older[11].partial, false);
  assert.equal(newer[0].end, 254);
  assert.equal(newer[0].gap, null); // do not substitute Jan 4
  assert.equal(newer[0].partial, true);
  assert.equal(newer[1], null);
  assert.equal(newer[2].gap, -0.01);
  assert.equal(newer[2].partial, true);
});
