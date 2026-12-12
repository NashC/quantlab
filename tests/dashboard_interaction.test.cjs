// Run with node --test tests/dashboard_interaction.test.cjs.
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const {test} = require('node:test');
const vm = require('node:vm');

const context = vm.createContext({});
for (const file of ['interaction.js','risk.js']) {
  vm.runInContext(readFileSync(join(__dirname, '../src/quantlab/dashboard', file), 'utf8'), context);
}
const {moveBounds, returnSample, histogram, underwater} = context;

test('handles cannot reverse, and panning never changes the interval count', () => {
  assert.deepEqual([...moveBounds(5,10,'start',20,20)], [9,10]);
  assert.deepEqual([...moveBounds(5,10,'end',-20,20)], [5,6]);
  assert.deepEqual([...moveBounds(5,10,'move',-20,20)], [0,5]);
  assert.deepEqual([...moveBounds(5,10,'move',20,20)], [15,20]);
  for (const part of ['start','end','move']) {
    for (let delta=-30;delta<=30;delta++) {
      const [a,b] = moveBounds(2,13,part,delta,20);
      assert.ok(a>=0 && a<b && b<=20);
      if (part==='move') assert.equal(b-a,11);
    }
  }
});

test('return windows use both visible endpoints and no outside closes', () => {
  const path = [1,100,80,100,50,1];
  assert.equal(returnSample(path,1,4,4),null);
  const sample = returnSample(path,1,4,2);
  assert.deepEqual([...sample.values],[-.375,0]);
  assert.equal(sample.negative,.5);
  const expected = [-.375,-.35625,-.1875,-.01875,0];
  sample.percentiles.forEach((p,i)=>assert.ok(Math.abs(p-expected[i])<1e-12));
  assert.deepEqual([...returnSample(path,1,4,3).percentiles],Array(5).fill(-.5));
});

test('common histogram counts every observation, with zero in the nonnegative band', () => {
  for (const samples of [[[0,0],[0,0]],[[.02,.04],[.01,.11]],[[-.08,-.001],[-.5,-.01]],
                         [[-.03,-1e-16,0,.01],[-.2,0,.1,.3]]]) {
    const {bins,zero,peak} = histogram(samples);
    assert.equal(bins[zero].from,0);
    assert.ok(peak>0 && bins.length<30);
    samples.forEach((row,j)=>{
      const count = bands=>bands.reduce((n,b)=>n+b.counts[j],0);
      assert.equal(count(bins), row.length);
      assert.equal(count(bins.slice(0,zero)), row.filter(x=>x<0).length);
    });
  }
  const {bins,step} = histogram([[-.01,0,.01],[99/100-1,0,101/100-1]]);
  assert.equal(step,.001);
  for (const {counts} of bins) assert.equal(counts[0],counts[1]);
});

test('recovery starts from the last high, includes entry cash and preserves open declines', () => {
  const results=underwater([-.01,0,0,-.1,-.2,-.2,-.05,0,-.11,-.1]);
  assert.deepEqual(structuredClone(results),[
    {peak:-1,trough:0,end:1,depth:-.01,open:false},
    {peak:2,trough:4,end:7,depth:-.2,open:false},
    {peak:7,trough:8,end:9,depth:-.11,open:true}
  ]);
  assert.equal(underwater([0,0,0]).length,0);
  assert.equal(underwater([0,-.2])[0].open,true);
});
