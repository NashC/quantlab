"use strict";
const assert=require("node:assert/strict");
for(const k of ["momentum","volatility","targets","compare"])require("../../src/quantlab/etf_signal_"+k+".js");
require("../../src/quantlab/etf_local_cost.js");
const data=JSON.parse(require("fs").readFileSync(process.argv[2],"utf8"));
let n=0;
for(const [key,m] of Object.entries(data.menus)){
 const p=data.panels[m.period];
 for(const [model,rule,frequency] of [["momentum","momentum","monthly"],["low_vol","volatility","monthly"],["quarterly","momentum","quarterly"]]){
  const settings={rule,frequency,count:["sectors","earlier"].includes(key)?3:10,lookback:rule==="momentum"?252:126,skip:21,buffer:0,start:Object.keys(m.counts).find(day=>p.days.indexOf(day)>=252&&["01","04","07","10"].includes(day.slice(5,7))),end:p.days.at(-1)};
  const plan=signalTargets(p,m,settings);
  for(const {fill,signal} of plan.decisions){
   assert.deepEqual(plan.targets[fill],m.targets[model][fill]);
   assert.equal(signal,p.days[p.days.indexOf(fill)-1]);n++;
  }
  assert.ok(compareSignals(p,plan,"marked",5).every(r=>Number.isFinite(r.cagr)));
 }
}
assert.equal(n,1253);
assert.ok(Math.abs(signalMomentum([.25,.5,100,99],3,3,1)-.875)<1e-12);
assert.equal(signalVolatility([.1,.1,99],2,2),0);
assert.equal(signalMomentum([.25,[.4],1],2,2,0),null);
assert.equal(signalVolatility([.25,null,1],2,2),null);
assert.throws(()=>signalMomentum([.2],1,1,1));
console.log(n,"prior-close selections matched");
