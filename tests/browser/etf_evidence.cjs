"use strict";
const assert=require("node:assert/strict");
for(const f of ["frontier","passive","risk_split","consistency"])require("../../src/quantlab/etf_"+f+".js");
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-12);
const baseline={cagr:.07,drawdown:.15};
const items=[[.06,.16],[.08,.11],[.09,.16],[.08,.11],[.08,.13]]
 .map(([cagr,drawdown],i)=>({baseline,funded:{cagr,drawdown},name:"Test "+i,weight:20}));
assert.deepEqual(allocationFrontier(items).map(x=>x.dominatedBy),
 ["Test 1 · 20%",null,null,null,"Test 1 · 20%"]);
assert.equal(allocationFrontier(items.slice(0,1))[0].dominatedBy,"Original holdings");
assert.throws(()=>allocationFrontier([{baseline,funded:{drawdown:NaN,cagr:0}}]),/drawdown/);
const example={start:"2016-01-04",entry:1,weight:25,paths:{
 days:["2016-01-05","2018-01-02","2020-01-04"],baseline:[10000,10000,10000]},
 passive:{reset:[10000,10000,6000,14000]},funded:{cagr:.03,drawdown:.08,volatility:.12,holdingsRisk:.15,strategyRisk:-.03}};
const [r]=passiveComparison(example);
// 75% unchanged cash, 25% passive. The sleeve's 40% loss becomes 10% on the account.
near(r.loss,.1);
assert.throws(()=>passiveComparison({...example,passive:{hold:[9990,10000,6000,14000]}}),/match/);
assert.throws(()=>riskSplit({...example,correlation:1.1}),/Invalid/);
near(r.drawdown,.02);near(r.cagr,.03-(1.1**.25-1));
assert.throws(()=>passiveComparison({...example,entry:0}),/do not match/);
near(riskSplit(example).strategy,-.03);
assert.throws(()=>riskSplit({...example,funded:{...example.funded,volatility:.11}}),/reconcile/);
const days=Array.from({length:253},(_,i)=>new Date(Date.UTC(2018,0,1+i)).toISOString().slice(0,10));
const path=days.map(()=>100),funded=path.slice(),details=[];
funded[5]=80;
rollingConsistency({days,baseline:path,funded},0,0,details);
assert.equal(details.length,1);
assert.equal(details[0].growthMiss,false);
assert.equal(details[0].lossMiss,true);
near(details[0].improvement,-20);
console.log("Passive sleeve, frontier ties, negative risk and missed limits passed");
