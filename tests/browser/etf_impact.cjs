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
