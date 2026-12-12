"use strict";
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const {test} = require('node:test');
const vm = require('node:vm');

const source = readFileSync(join(__dirname, '../src/quantlab/dashboard/metrics.js'), 'utf8');

// The trace must use saved full-run summaries and exact source decimals. Give it
// no chart bounds, visible series, timeline controller or float wealth arrays.
function fixture() {
  const dates = ['2024-02-28', '2024-02-29', '2024-03-01', '2024-03-04'];
  const names = ['Trend', 'SPY', '80/20 mix'];
  // Final balances equal 100 × (1 + saved CAGR) ^ (5 / 365.25).
  const portfolios = [
    {portfolio:'trend', cagr:'0.3525', max_drawdown:'0.20', ending_wealth_usd:'100.41420898388207737899359774881484657524356143024'},
    {portfolio:'buy_hold_spy', cagr:'-0.02', max_drawdown:'0.30', ending_wealth_usd:'99.972347824853164128237091071274701563352746013651'},
    {portfolio:'buy_hold_80_20', cagr:'0.03', max_drawdown:'0.10', ending_wealth_usd:'100.04047198268968679278842791688242424503057000635'}
  ];
  const data = {drawdownSources:[
    {peak:-1, trough:0, recovery:3, peakUSD:'100', troughUSD:'80', recoveryUSD:portfolios[0].ending_wealth_usd},
    {peak:1, trough:2, recovery:null, peakUSD:'140', troughUSD:'98', recoveryUSD:null},
    {peak:0, trough:1, recovery:3, peakUSD:'100', troughUSD:'90', recoveryUSD:portfolios[2].ending_wealth_usd}
  ]};
  const app = {
    dates, last:3, names, data, metrics:{portfolios, starting_cash_usd:'100'}, NA:'—',
    period:dates[0]+' – '+dates[3], dateLabel:x=>x, stamp:d=>new Date(d), dot:i=>names[i],
    fmt:String, esc:String, usd:x=>'$'+x, pct:x=>x==null?'—':(100*x).toFixed(2)+'%',
    pp:x=>(x>0?'+':'')+(100*x).toFixed(2)+' pp'
  };
  vm.runInNewContext(source, app);
  return app;
}

test('CAGR uses full elapsed calendar days and displays exact archived results before rounding', () => {
  const app = fixture();
  const html = app.metricDetails('cagr', 1);
  assert.match(html, /2024-02-28 – 2024-03-04/);
  assert.match(html, /365\.25 \/ 5/);
  assert.match(html, /5 calendar days/);
  assert.match(html, /100\.41420898388207737899359774881484657524356143024<\/code>/);
  assert.match(html, /35\.25%/);
  assert.match(html, /\+37\.25 pp/);
  assert.doesNotMatch(html, /buy_hold_80_20/);
  assert.match(app.metricDetails('cagr', 2), /\+32\.25 pp/);
});

test('signed maximum drawdown compares distinct declines with initial cash, first-close trough and open recovery', () => {
  const app = fixture();
  const html = app.metricDetails('max_drawdown', 1);
  assert.match(html, /Initial cash/);
  assert.match(html, /Trough · 2024-02-28/);
  assert.match(html, /Recovery · 2024-03-04/);
  assert.match(html, /Peak · 2024-02-29/);
  assert.match(html, /Unrecovered/);
  assert.match(html, /-20\.00%/);
  assert.match(html, /\+10\.00 pp/);
  const mix = app.metricDetails('max_drawdown', 2);
  assert.match(mix, /buy_hold_80_20/);
  assert.match(mix, /-10\.00 pp/);
  assert.doesNotMatch(mix, /Unrecovered|buy_hold_spy/);
});

test('a path with no loss does not invent a trough or an open recovery', () => {
  const app = fixture();
  app.data.drawdownSources[1] = null;
  app.metrics.portfolios[1].max_drawdown = '0';
  const html = app.metricDetails('max_drawdown', 1);
  assert.match(html, /No decline below a prior high/);
  assert.doesNotMatch(html, /Unrecovered|undefined|null/);
  assert.match(html, /-20\.00 pp/);
});
