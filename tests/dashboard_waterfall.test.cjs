const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const {test} = require('node:test');
const vm = require('node:vm');

const source = readFileSync(join(__dirname, '../src/quantlab/dashboard/waterfall.js'), 'utf8');
const app = {
  bar:(name,label)=>name+label, note:s=>s, esc:String,
  signed:value=>value>0?'+':'', fmt:(value,digits=2)=>value.toFixed(digits),
  pct:(value,digits,sign)=>(sign?app.signed(value):'')+(value*100).toFixed(digits)+'%'
};
vm.runInNewContext(source,app);
const {waterfallModel} = app;
function saved(less_equity,timing,trading_costs,relative_log_growth) {
  return {less_equity,timing,trading_costs,relative_log_growth};
}
function render(attribution,ending,benchmark) {
  app.diag = {attribution};
  app.trend = {ending_wealth_usd:ending};
  app.spy = {ending_wealth_usd:benchmark};
  return app.attributionWaterfall();
}

test('SPY waterfall connects the three steps, including a reversal through zero', () => {
  const inputs = Object.freeze(saved('-0.125','0.25','-0.0625','0.0625'));
  const model = waterfallModel(inputs,Math.exp(1/16),1);
  assert.equal(model.zero,50);
  assert.deepEqual(Array.from(model.rows, row=>[row.start,row.end]), [[50,0],[0,100],[100,75],[50,75]]);
  // Equal and opposite exposure and timing leave only the net effect of fees.
  const down = waterfallModel(saved(-.125,.125,-.0625,-.0625),Math.exp(-1/16),1);
  assert.equal(down.zero,100);
  assert.deepEqual(Array.from(down.rows, row=>[row.start,row.end]), [[100,0],[0,100],[100,50],[100,50]]);
  assert.ok(down.relative<0);
});

test('the saved net log difference and ending wealth ratio use different units', () => {
  // $125 vs $100 with a 25% timing advantage and no costs. The net effect
  // is about 22.31 log points despite the 25% relative increase.
  const log = '0.22314355131420975576629509030983450337460108554801';
  const html = render(saved('0',log,'0E-48',log),'125','100');
  assert.match(html,/data-effect="relative_log_growth"[^]*?class="wf-value">\+22\.31</);
  assert.match(html,/class="wf-ratio">1\.2500×</);
  assert.match(html,/class="wf-relative">\+25\.00%</);
  assert.ok(html.includes('<code>'+log+'</code>'));
  assert.match(html,/hindsight/);
  assert.match(html,/Log points/);
});

test('flat paths and cancelling decimal fractions yield a finite total anchored at zero', () => {
  const flat = saved(0,0,0,0);
  const model = waterfallModel(flat,100,100);
  assert.ok(model.rows.every(row=>row.start===50 && row.end===50));
  assert.doesNotMatch(render(flat,100,100),/NaN|Infinity|unavailable/);
  const cancellation = waterfallModel(saved('.1','.2','-.3','0'),100,100);
  assert.equal(cancellation.rows[2].end,cancellation.zero);
  assert.equal(cancellation.rows[3].end,cancellation.zero);
});

test('missing diagnostics, invalid balances and inconsistent saved values never draw a waterfall', () => {
  const flat = saved(0,0,0,0);
  for (const input of [
    [undefined,100,100], [flat,0,100], [flat,100,Infinity], [flat,100,101],
    [saved(.1,.2,-.29999999,0),100,100],
    ...[null,undefined,'',false,{},'0x00','NaN','1e999'].map(x=>[saved(x,0,0,0),100,100])
  ]) {
    const html = render(...input);
    assert.match(html,/Attribution unavailable/);
    assert.doesNotMatch(html,/<table|wf-ratio|NaN|Infinity/);
  }
});
