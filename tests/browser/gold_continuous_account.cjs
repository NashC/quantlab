const assert=require("node:assert/strict");
require("../../src/quantlab/etf_local_cost.js");
require("../../src/quantlab/gold_continuous.js");
const a={signal:"2018-12-31",days:["2019-01-02","2019-03-29"],picks:{momentum_63:[[1,"A"]]},tape:{1:[.99,.1,.2]},cash:[]};
const b={signal:"2019-03-29",days:["2019-04-01","2019-06-28"],picks:{momentum_63:[[2,"B"]]},tape:{2:[.8,.05]},cash:[]};
const d={quarters:[a,b],funds:{}};
const p={rule:"momentum_63",first:0,last:1,count:1,policy:"strict",bp:0};
assert.deepEqual(continuousLeg(d,p).path.map(x=>+x.toFixed(6)),[1,1.1,1.32,1.386]);
const rate=.001;
const expected=1.386/(1+rate)*(1-rate)/(1+rate);
assert(Math.abs(continuousLeg(d,{...p,bp:10}).nav-expected)<1e-12);
a.tape[1][2]=null;
for(const policy of ["strict","cash","gross"])
 assert.match(continuousLeg(d,{...p,policy}).reason,/rebalance price/);
a.tape[1][2]=.2;
a.picks.momentum_63.push([3,"C"]);a.tape[3]=[null,.99,.99];
b.picks.momentum_63.push([3,"C"]);b.tape[3]=[.99,.1];
assert(Math.abs(continuousLeg(d,{...p,count:2,policy:"cash"}).nav-1.16*1.075)<1e-12);
const g={quarters:[{signal:"2019-01-01",days:["2019-01-02","2019-01-03","2019-01-04"],
 picks:{momentum_63:[[1,"A"],[2,"B"]]},tape:{1:[0,0,null],2:[0,null,0]},cash:[]}],funds:{ETF:2}};
const config={...p,count:2,last:0};
assert.match(continuousLeg(g,config).reason,/B · 2019-01-03/);
g.quarters[0].cash=[[2,1,.05]];
assert.match(continuousLeg(g,{...config,policy:"gross"},"ETF").reason,/ETF · 2019-01-03/);
assert.match(continuousLeg(g,{...config,policy:"gross"}).reason,/A · 2019-01-04/);
g.quarters[0].days[2]="2021-01-04";
assert.throws(()=>continuousLeg(g,config),/calendar/);
