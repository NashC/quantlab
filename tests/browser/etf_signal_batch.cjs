"use strict";
const assert=require("node:assert/strict");
for(const k of ["momentum","volatility","targets","compare","grid","neighbors","ranking","forward","ties","matched","stability","report","direction","friction","fixed","months","contributions","gearing","overlap","sectors","limits","correlation","exclusions","diversify"])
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
const left={path:[.99,1.2,1.1,1.15],drag:-12,cagr:.15},right={path:[1,1.1,1.1,1],drag:-2,cagr:0};
const direction=signalDirection(left,right),monthly=signalMonths(["2019-01-02","2019-01-03","2019-02-01","2019-02-02"],left,right);
assert.equal(signalMonths(["2019-01-01"],left,right),null);
assert.equal(signalDirection(left,{path:[1]}),null);
assert.equal(signalFriction({drag:0},right),null);
assert.equal(monthly.months[1].opening,monthly.months[0].closing);
assert.equal(monthly.worst.month,"2019-02");
assert.ok(Math.abs(direction.up-.11)<1e-12&&Math.abs(direction.down-.15)<1e-12);
assert.ok(Math.abs(Object.values(direction).reduce((a,b)=>a+b)-.15)<1e-12);
assert.equal(signalFriction(left,right).gross,.151);
assert.equal(signalDirection(left,{reason:"gap"}),null);
assert.equal(signalMonths([],null,right),null);
const snapshot={signal:"2016-07-29",available:"2016-07-29",code:"A",source:"test",holdings:{X:.4,Y:.6}};
assert.throws(()=>signalEvidence([{...snapshot,available:"2016-08-01"}]));
assert.throws(()=>signalEvidence([{...snapshot,holdings:{X:.4}}]));
assert.throws(()=>signalEvidence([snapshot,snapshot]));
const evidence=signalEvidence([snapshot,{...snapshot,code:"B",holdings:{X:.5,Z:.5}}]).get(snapshot.signal);
assert.equal(signalOverlap({A:.5,B:.5},evidence).highest.shared,.4);
assert.equal(signalOverlap({A:.5,C:.5},evidence).highest,null);
assert.equal(signalGearing("2019-01-02",{DUST:1},new Map()).unknown,1);
const flags=signalGearing("2020-04-01",{DUST:1},new Map());
assert.equal(flags.inverse,1);assert.equal(flags.leveraged,1);
assert.equal(signalSectors({GDXJ:.5,SIL:.5}).weight,1);
assert.equal(signalGearing("2020-04-01",{DUST:1},new Map([["DUST",{multiple:1}]])).unknown,1);
assert.deepEqual(signalSectors({XLK:.5,XLE:.5}).leaders,["Technology","Energy"]);
assert.equal(signalOverlap({A:.4,B:.4,C:.2},evidence).mean,.4);
assert.throws(()=>signalEvidence([{...snapshot,holdings:{" X":1}}]));
assert.throws(()=>signalContributions({}, {from:1,to:4},{path:[1],fees:0},"strict"),/complete/);
assert.equal(signalWithinCap("GDXJ",["SIL","GOEX"],5),false);
assert.equal(signalWithinCap("EDV",["TLT","ZROZ"],5),false);
assert.equal(signalWithinCap("XLK",["GDXJ","GOEX"],5),true);
const wave=Array.from({length:63},(_,i)=>Math.sin(i)*.01);
const returns={columns:{A:wave.concat(1),B:wave.concat(-1),C:wave.map(x=>-x),D:wave.map(()=>0)}};
const allow=signalCorrelationFilter(returns,63);
assert.ok(allow("A",[])&&!allow("B",["A"])&&allow("C",["A"])&&!allow("D",[]));
assert.equal(signalCorrelationFilter(returns,62)("A",[]),false);
const product=signalProductFilter("2020-04-01",evidence);
assert.equal(product("DUST"),"excluded");
assert.equal(product("C"),"unknown");
assert.equal(signalWithinCap("XME",["GDX","SIL"],5),false);
const summary=signalScreenSummary([{variants:[{name:"A",reason:"gap"}]},{variants:[{name:"A",edge:.1,relief:0,changes:0}]}]);
assert.equal(summary[0].n,1);assert.equal(summary[0].edge,.1);
assert.equal(signalCorrelationFilter({columns:{A:[-1,...wave.slice(1)]}},63)("A",[]),false);
// Earlier holdings must not displace a higher-ranked correlated challenger at buffer zero.
const columns={A:wave.concat(.01,.02),B:wave.concat(.01,.02),C:wave.map(x=>-x).concat(-.01,-.02)};
const sample={days:Array.from({length:65},(_,i)=>"2019-01-01") ,columns};
sample.days[63]="2019-04-01";sample.days[64]="2019-04-02";
const fills=sample.days.slice(63);
const plans={from:63,to:64,targets:Object.fromEntries(fills.map(d=>[d,["2019-03-29",{B:.5,C:.5}]]))};
const ranks=new Map(fills.map((d,i)=>[d,(i?"ABC":"BCA").split("").map(code=>({code}))]));
for(const buffer of [0,1]){
 const fold={winner:{count:2,buffer},results:[{cagr:0,drawdown:0}]};
 const corr=signalDiversify(sample,plans,ranks,fold,new Map(),"strict",0).find(v=>v.name==="Correlation");
 assert.deepEqual(Object.keys(corr.orders[fills[1]][1]),buffer?["B","C"]:["A","C"]);
}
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
 assert.equal(signalFixed(panel,menu,a.winner,a,"strict",0).edge,0);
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
