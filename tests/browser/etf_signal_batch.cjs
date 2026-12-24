"use strict";
const assert=require("node:assert/strict");
for(const k of ["momentum","volatility","targets","compare","grid","neighbors","ranking","forward","ties","matched","stability","report"])
 require("../../src/quantlab/etf_signal_"+k+".js");
require("../../src/quantlab/etf_local_cost.js");
const base={rule:"momentum",frequency:"monthly",skip:0,count:1,buffer:0};
assert.throws(()=>signalGrid(base,"2,","1"));
assert.throws(()=>signalGrid(base,"2,3,4,5","1,2,3,4"));
const grid=signalGrid(base,"3,2,3","1,2");
const runs=grid.map((s,i)=>({s,net:{cagr:i,drawdown:i},high:{cagr:i-.1}}));
const cells=signalRanking(signalNeighbors(runs));
assert.equal(cells[0].floor,.9);
assert.equal(cells[0].maxChange,-1);
assert.equal(cells[0].minChange,-2);
runs[0].net={reason:"blocked"};
assert.equal(signalRanking(signalNeighbors(runs)).filter(x=>x.rank).length,1);
assert.throws(()=>signalGrid({...base,skip:3},"3,5","1"),/skipped/);
const pair=signalTies([{code:"A",score:1},{code:"B",score:1+1e-14},{code:"C",score:2}],{B:1});
assert.equal(pair.length,1);assert.equal(pair[0].included,"B");
const samples=[{winner:grid[0],valid:1,results:[{cagr:2,path:[1]},{cagr:1},{reason:"gap"}]},
 {winner:grid[1],valid:2,results:[{cagr:1},{cagr:2},{cagr:1}]},{reason:"gap"},{winner:grid[0],valid:2}];
const matched=signalMatched(samples),stability=signalStability(samples);
assert.deepEqual(matched[0],{name:"Equal universe",wins:1,ties:0,losses:1,matched:2,missing:2,median:0,worst:-1});
assert.equal(matched[1].wins,0);assert.equal(matched[1].matched,1);
assert.equal(stability.blocked,1);
assert.equal(signalMatched([{results:[{cagr:.1+1e-14},{cagr:.1}]}])[0].ties,1);
assert.equal(stability.changes,1);assert.equal(stability.adjacent,1);assert.equal(stability.missing,1);
globalThis.signalDataHash="test";
assert.ok(!JSON.stringify(signalReport({bp:5},cells,samples,matched,stability)).includes('"path"'));
async function check(){
 const days=[],menu={counts:{},targets:{equal:{}}};
 for(let i=0;i<37;i++){
  const month=new Date(Date.UTC(2016,i,1)).toISOString().slice(0,7);
  const fill=month+"-01";
  if(i){
   menu.counts[fill]=2;menu.targets.equal[fill]=[days.at(-1),{SPY:.5,B:.5}];
  }
  days.push(fill,month+"-02",month+"-03");
 }
 const panel={days,columns:{SPY:days.map(()=>.001),B:days.map(()=>0)}};
 const models=grid.map(s=>({...s,start:days[3],end:days.at(-1)}));
 const run=async()=> (await signalForward(panel,menu,models,"strict",0))[0];
 await assert.rejects(signalForward(panel,menu,models.map(s=>({...s,end:days.at(-2)})),"marked",0),/complete/);
 const counts={...menu.counts};delete counts[days[6]];
 await assert.rejects(signalForward(panel,{...menu,counts},models,"marked",0),/consecutive/);
 const capped=models.map(s=>signalTrial(panel,menu,s,"marked",100,true));
 assert.ok(capped.every(x=>Number.isFinite(x.net.cagr)&&x.high===null));
 assert.ok(signalRanking(signalNeighbors(capped)).every(x=>x.rank===null));
 const a=await run();
 assert.equal(a.winner.count,1);assert.equal(a.winner.lookback,2);
 assert.equal(a.cut,days[74]);assert.equal(a.test,days[75]);
 assert.ok(Math.abs(a.results[0].nav-1.001**35)<1e-12);
 panel.columns.SPY[76]=null;
 const b=await run();
 assert.deepEqual(a.winner,b.winner);assert.equal(a.score,b.score);
 assert.match(b.results[0].reason,/unpriced/);
 assert.equal((await signalForward(panel,menu,models.map(s=>({...s,end:days[107]})),"marked",0)).length,0);
 console.log("Grid, neighborhood, fee floor, chronological selection and blocked test passed");
}
check().catch(e=>{console.error(e);process.exitCode=1;});
