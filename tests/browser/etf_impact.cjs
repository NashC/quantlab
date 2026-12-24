"use strict";
require("../../src/quantlab/etf_impact.js");
const assert=require("node:assert/strict");
const close=(a,b)=>assert.ok(Math.abs(a-b)<1e-8,[a,b].join(" vs "));
const b=Buffer.alloc(16);b.writeDoubleLE(.1,0);b.writeDoubleLE(-.2,8);
const data={symbols:["AAA"],columns:[b.toString("base64")],entry:1,
 days:["2019-12-31","2020-01-02","2020-01-03","2020-01-06"],
 strategy:[10000,9995,11000,12000],initial:{AAA:.5},charges:6,turnover:[[1,5000],[2,1000]],fee_bp:10};
const snap={weights:{AAA:.8,CASH:.2}};
const gross=10000/(1+.0008),end=gross*(.2+.8*1.1*.8);
for(const x of [0,.2,1]){
 const {baseline,funded}=estimateImpact(snap,data,x);
 close(baseline.end,end);close(funded.end,x*12000+(1-x)*end);
 close(funded.cost,(1-x)*(10000-gross)+x*6);
 close(funded.largest,((1-x)*gross*.8+x*9995*.5)/((1-x)*gross+x*9995));
 close(funded.turnover,(gross*.8*(1-x)+5000*x)/10000+x*1000/((1-x)*gross*1.08+x*11001));
}
close(estimateImpact({weights:{CASH:1}},data,0).baseline.end,10000);
assert.throws(()=>estimateImpact({weights:{BBB:1}},data,.2),/BBB/);
assert.throws(()=>estimateImpact(snap,data,1.2));
// Independent fixed-share account. Charge 10 bp on the funded purchases
// and calculate each sleeve's dollar profit from two price changes.
const price=[100,110,88],fraction=.2;
const initialEquity=8000/(1+.8*.001),units=initialEquity*.8/100;
const account=price.map((p,i)=>initialEquity*.2+units*p+fraction*data.strategy[i+1]);
const actual=estimateImpact(snap,data,fraction).funded;
close(actual.end,account.at(-1));
close(actual.drawdown,Math.max(1-account[0]/10000,1-account[2]/account[1]));
close(actual.cost,units*100*.001+1.2);
close(actual.cagr,(account.at(-1)/10000)**(365.25/6)-1);

// Two-pass sample covariance from independently marked sleeve positions.
const diff=(a,i)=>a[i+1]-a[i];
const sleeve=[8000,...price.map(p=>units*p+initialEquity*.2)];
const capital=[10000,...account];
const h=[0,1,2].map(i=>diff(sleeve,i)/capital[i]);
const s=[0,1,2].map(i=>fraction*diff(data.strategy,i)/capital[i]);
const ret=[0,1,2].map(i=>diff(capital,i)/capital[i]);
const avg=a=>a.reduce((v,w)=>v+w,0)/a.length;
const cov=(a,b)=>252*a.reduce((v,w,i)=>v+(w-avg(a))*(b[i]-avg(b)),0)/(a.length-1);
const vol=Math.sqrt(cov(ret,ret));
close(actual.volatility,vol);
close(actual.strategyRisk,cov(s,ret)/vol);
close(actual.holdingsRisk,cov(h,ret)/vol);
close(actual.holdingsRisk+actual.strategyRisk,vol);
close(estimateImpact(snap,data,.8).overlap,.5);
const cashOnly=estimateImpact({weights:{CASH:1}},data,.5);
close(cashOnly.overlap,0);
close(cashOnly.baseline.volatility,0);
close(cashOnly.baseline.strategyRisk,0);
close(cashOnly.funded.holdingsRisk,0);
const hedge=estimateImpact(snap,{...data,strategy:[10000,10000,9900,10100]},.1);
assert.ok(hedge.funded.strategyRisk<0);
close(hedge.funded.holdingsRisk+hedge.funded.strategyRisk,hedge.funded.volatility);
const short=estimateImpact({weights:{CASH:1}},{...data,days:data.days.slice(0,2),strategy:data.strategy.slice(0,2),turnover:[]},0);
assert.equal(short.baseline.volatility,null);
const updated={...data,columns:[Buffer.alloc(16).toString("base64")]};
close(estimateImpact(snap,updated,.3).baseline.end,gross);
close(estimateImpact(snap,data,.3).baseline.end,end);
const oldAtob=globalThis.atob;
try{
 globalThis.atob=()=>assert.fail("Slider adjustment re-decoded cached prices");
 close(estimateImpact(snap,data,.7).baseline.end,end);
}finally{globalThis.atob=oldAtob;}
assert.throws(()=>estimateImpact(snap,{...data,strategy:[10000]},.2));
assert.throws(()=>estimateImpact(snap,{...data,turnover:[[1,100],[1,200]]},.2));

// The fixed-share reference uses the initial sleeve weights only at entry.
const basePath=sleeve.map(v=>v/(1-fraction));
const netReturns=path=>path.slice(1).map((v,i)=>v/path[i]-1);
const baseReturns=netReturns(basePath),stratReturns=netReturns(data.strategy);
const baseVol=Math.sqrt(cov(baseReturns,baseReturns)),stratVol=Math.sqrt(cov(stratReturns,stratReturns));
const independentVol=x=>{
 const r=netReturns(basePath.map((v,i)=>(1-x)*v+x*data.strategy[i]));
 return Math.sqrt(cov(r,r));
};
for(const x of [.05,.2,.5,.8,.95]){
 const report=estimateImpact(snap,data,x),epsilon=1e-5;
 close(report.correlation,cov(baseReturns,stratReturns)/baseVol/stratVol);
 close(report.funded.diversification,(1-x)*baseVol+x*stratVol-independentVol(x));
 close(report.funded.marginalRisk,(independentVol(x+epsilon)-independentVol(x-epsilon))/(2*epsilon));
}
for(const x of [0,1])close(estimateImpact(snap,data,x).funded.diversification,0);
assert.equal(short.correlation,null);
assert.equal(short.funded.marginalRisk,null);
assert.equal(short.funded.diversification,null);
assert.equal(cashOnly.correlation,null);
assert.equal(estimateImpact({weights:{CASH:1}},data,0).funded.marginalRisk,null);
const identical=estimateImpact(snap,{...data,strategy:basePath},.5);
close(identical.correlation,1);
close(identical.funded.marginalRisk,0);
close(identical.funded.diversification,0);
// Verify the marginal slope by repricing the actual drifting blend, including endpoints.
for(const x of [0,.1,.25,.9,1]){
 const step=1e-6;
 const report=estimateImpact(snap,data,x);
 const v=independentVol(x);
 const slope=x===0?(-3*v+4*independentVol(step)-independentVol(2*step))/(2*step):
             x===1?(3*v-4*independentVol(1-step)+independentVol(1-2*step))/(2*step):
             (independentVol(x+step)-independentVol(x-step))/(2*step);
 assert.ok(Math.abs(report.funded.marginalRisk-slope)<1e-7);
}
