"use strict";
const assert=require("node:assert/strict");
require("../../src/quantlab/etf_local_cost.js");
require("../../src/quantlab/etf_gold.js");
const days=["2020-01-02","2020-01-03","2020-01-06","2020-01-07"];
const leg={orders:{
 [days[0]]:{ids:{"1":"AAA","2":"BBB"},signal:"2019-12-31"},
 [days[2]]:{ids:{"2":"BBB"},signal:days[1]}
},values:{"1":{0:0},"2":{0:0,1:0,2:0,3:.1}},
events:[{day:days[1],id:1,cash:12,price:10}]};
const run=bp=>goldReplay({days,legs:[leg]},bp)[0];
assert.ok(Math.abs(run(0).nav-1.21)<1e-12);
// Initial entry, then cash-only acquisition and reinvestment. No sale fee.
const entry=1/1.001, after=(1.1*entry+.001*.5*entry)/1.001;
assert.ok(Math.abs(run(10).nav-after*1.1)<1e-12);
leg.events=[];
assert.match(run(0).reason,/unpriced holding/);
assert.throws(()=>goldReplay({days:[...days,"2021-01-04"],legs:[leg]},0),/calendar/);
