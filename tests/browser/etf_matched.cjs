"use strict";
const assert=require("node:assert/strict");
for(const part of ["stress","matched","consistency","sweep"])require("../../src/quantlab/etf_"+part+".js");
(async()=>{
 const days=[];
 for(let d=new Date("2018-01-02");days.length<295;d.setUTCDate(d.getUTCDate()+1))
  if(d.getUTCDay()%6&&!["2018-01-15","2018-02-19","2018-03-30","2018-05-28","2018-07-04","2018-09-03","2018-11-22","2018-12-05","2018-12-25","2019-01-01","2019-01-21","2019-02-18"].includes(d.toISOString().slice(0,10)))days.push(d.toISOString().slice(0,10));
 const baseline=days.map(()=>100),funded=baseline.slice();
 funded[10]=75;
 // Three windows start at indices 0, 21 and 42. Only the first sees the loss.
 assert.deepEqual(rollingConsistency({days,baseline,funded},0,0),{count:3,passed:2,worst:0});
 assert.equal(rollingConsistency({days,baseline,funded},NaN,0).passed,null);
 assert.equal(rollingConsistency({days,baseline,funded},0,1).passed,0);
 assert.throws(()=>sweepAllocations([],{},[0,101]),/percentages/);
 const rows=["A","B"].map(id=>({id,name:id,days,fee:5,end:days.at(-1),wealth:baseline}));
 const ref={days,fee_bp:5,strategy:baseline,entry:1,symbols:["ABC"],columns:["example"]};
 await assert.rejects(loadMatched([{...rows[0],days:days.filter((_,i)=>i!==4)},rows[1]],async()=>ref),/missing/);
 await assert.rejects(loadMatched([rows[0],{...rows[1],days:days.slice(1)}],async()=>ref),/sessions differ/);
 assert.throws(()=>rollingConsistency({days,baseline,funded:days.map(()=>0)},0,0),/matching/);
 const pair=await loadMatched(rows,async()=>({...ref}));
 assert.equal(pair[1].input.columns,pair[0].input.columns);
 for(const override of [{entry:2},{columns:["changed"]},{symbols:["XYZ"]},{fee_bp:0},{strategy:funded}]){
  await assert.rejects(loadMatched(rows,async({id})=>id==="A"?ref:{...ref,...override}),/differ|changed/);
 }
 await assert.rejects(loadMatched([rows[0],{...rows[1],fee:6}],async()=>ref),/identical/);
 await assert.rejects(loadMatched([rows[0],rows[0]],async()=>ref),/distinct/);
 console.log("Matched input and rolling-window checks passed.");
})().catch(e=>{console.error(e);process.exitCode=1;});
