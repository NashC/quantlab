"use strict";
const assert=require("node:assert/strict");
for(const k of ["momentum","volatility","targets","compare","grid","neighbors","ranking","forward","ties","matched","stability","report","direction","friction","fixed","months","contributions","gearing","overlap","sectors","limits","correlation","exclusions","diversify","sensitivity","sizing","targeting","robustness","controls","reserve","ratios","ladder","passivecontrols","bridge","alternatives","scorecard","mixes","rolling","continuous","weights","allocations","schedule","episodes","scatter","explorer","groupshelf","groupopen","grouprank","groupcsv","fixedrule","fundhold","fundbreadth","fundtrades","sizeannual","sizecadence","sizedelay","sizecsv","sizegrid","sizecapture","sizestress","sizelimits","funddaily","funddrift","fundloss","fundintervals","groupexport","groupreplay","fundrolling","fundlimits","windowfinder","shortfall","fundrisk","fundset","basketwindow","basketgaps","basketcontrols","guidecadence","peermonth","basketreview","basketshelf","peerchanges","basketkey","peerfinder","warmsearch","fundrelative","fundimport","fundpin","fundprofit","fundedge","fundcustom","fundcontrol","fundledger","fundreport","fundexposure","fundrecovery","fundcosts","fundyears","datedpeers","rotation","fundedguide","guidepair","journal","assets","cycles","quick","longhistory","families","sweep","guided","tune","regime","resample","center","carry","breakdown","guard","blendfile","multi","span","chronology","overview","profile","qualification","minimum","memo","reach","weighted","resilience","league","lab","paired","validation","eras","fees","research","scope","ready","subset","desk","archive","basket","shocks","recipe","studio","universe","bound","library","solver","estimate","optwalk","decisions"])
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
const market={columns:{A:wave,B:wave.map(r=>2*r)}};
const iw=signalInverseWeights(market,63,{A:.5,B:.5});
assert.ok(Math.abs(iw.A-2/3)<1e-12);
const target=signalVolTarget(market,63,iw);
assert.ok(target.cash>0&&Math.abs((1-target.cash)*target.vol-.10)<1e-12);
const cashPanel={days:["2019-01-02","2019-01-03"],columns:{A:[0,.1]}};
const cashPlan={"2019-01-02":["2018-12-31",{A:.5}]};
assert.ok(Math.abs(replayTargets(cashPanel,cashPlan,"strict",10,undefined,true).nav-1.05/1.0005)<1e-12);
assert.throws(()=>signalInverseWeights(market,62,{A:1}));
assert.throws(()=>signalVolTarget({columns:{A:wave.map(()=>null)}},63,{A:1}));
assert.throws(()=>signalCorrelationFilter(market,63,1,.8));
assert.throws(()=>signalInverseWeights(market,63,{}));
assert.throws(()=>signalVolTarget(market,63,{A:1.2,B:-.2}));
assert.equal(signalVolTarget({columns:{A:wave.map(x=>x/10)}},63,{A:1}).cash,0);
const liquidate={...cashPlan,"2019-01-03":["2019-01-02",{}]};
assert.ok(Math.abs(replayTargets(cashPanel,liquidate,"strict",10,undefined,true).nav-(1.05-.00055)/1.0005)<1e-12);
assert.equal(signalRatios([1,1.2,.8,1,1.2],.2).recovery,2);
assert.equal(signalRatios([.9,.8,.95],-.05).recovery,null);
assert.equal(signalRatios([1,1],0).sharpe,null);
assert.equal(signalRatios([1,1.1],.1).sortino,null);
assert.equal(signalRatios([1,1.1],.1).calmar,null);
assert.ok(Math.abs(signalVolTarget(market,63,iw,.08).weights.A/target.weights.A-.8)<1e-12);
assert.equal(signalExposureSpy(cashPlan)["2019-01-02"][1].SPY,.5);
const bm={targets:{equal:{d:["s",{BIL:1}]}}},bpnl={columns:{BIL:[0,.01]}},range={from:0,to:1},bo={d:["s",{A:.6,BIL:.2}]};
const merged=signalBillOrders(bpnl,bm,range,bo);
assert.ok(Math.abs(merged.d[1].BIL-.4)<1e-12);assert.equal(bo.d[1].BIL,.2);
assert.throws(()=>signalBillOrders(bpnl,{targets:{equal:{}}},range,bo),/outside/);
assert.throws(()=>signalBillOrders({days:["d","e"],columns:{BIL:[0,[.01]]}},bm,range,bo),/strict/);
assert.equal(signalExposureSpy(bo,"BIL").d[1].SPY,.6);
assert.deepEqual(signalExposureSpy({d:["s",{BIL:.8}]},"BIL").d[1],{});
assert.throws(()=>signalBillOrders(bpnl,bm,range,{d:["s",{A:-.1}]}),/weight/);
assert.equal(signalRatios([1,1.2,.8,1,1.2],.2).underwater,3);
assert.equal(signalRatios([.9,.8,.95],-.05).underwater,3);
assert.throws(()=>signalRatios([1,1],NaN));
const bridge=signalBridge(["SPY","Selected","Screened","Sized","Targeted"].map((id,i)=>({id,net:{cagr:i*.05}})));
assert.equal(bridge.total,.2);
assert.ok(Math.abs(bridge.total-bridge.selection-bridge.screen-bridge.sizing-bridge.timing)<1e-12);
assert.ok(signalBridge([]).reason);
const px={days:["a","b","c","d"],columns:{BIL:[0,0,0,0],SPY:[-.1,-.1,.9,0],AGG:[0,0,0,0],A:[.1,.1,-.9,0]}};
const pm={targets:{equal:{c:["b",{BIL:.25,SPY:.25,AGG:.25,A:.25}]}}};
const pp={from:2,to:3,targets:{c:["b",{A:.5,SPY:.5}]}};
const alt=signalAlternatives(px,pm,pp,{rule:"momentum",lookback:2,skip:0});
assert.deepEqual(alt[0].orders.c[1],{BIL:1});
assert.deepEqual(alt[1].orders.c[1],{A:.5,BIL:.5});
assert.equal(signalPassive(px,pm,pp)[1].orders.c[1].AGG,.4);
delete pm.targets.equal.c[1].BIL;
assert.ok(signalPassive(px,pm,pp)[0].reason);
assert.ok(signalAlternatives(px,pm,pp,{rule:"momentum",lookback:2,skip:0})[1].reason);
assert.equal(alt[0].switches,1);assert.equal(alt[1].switches,1);
assert.ok(signalPassive(px,pm,pp,[["bad",{A:.9}]])[0].reason);
const rankingExample=signalStandings([{scorecard:{rows:[{id:"SPY",net:{cagr:.1}},{id:"near",net:{cagr:.1+1e-15}},{id:"gap",reason:"gap"}]}}]);
assert.deepEqual(rankingExample.map(r=>r.rank),[1,1,undefined]);
assert.throws(()=>signalMixes([100,-1,0,0,1]));
assert.throws(()=>signalMixes([30,30,30,30,30]));
assert.deepEqual(signalMixes([100,0,0,0,0]).at(-1)[1],{SPY:1});
const ends=Array.from({length:61},(_,i)=>new Date(Date.UTC(2015,1+i,0)).toISOString().slice(0,10));
const growth=ends.map((_,i)=>1.01**i);
assert.equal(signalRolling(ends,growth,growth,36).rows.length,25);
assert.equal(signalRolling(ends,growth,growth,60).wins,0);
assert.equal(signalRolling(ends,growth,growth,60).rows.length,1);
assert.throws(()=>signalMixes(new Array(5)));
assert.throws(()=>signalRolling(ends,growth,growth.map((v,i)=>i?v:0),36));
const gap=ends.filter((_,i)=>i!==5);
assert.throws(()=>signalRolling(gap,growth.slice(1),growth.slice(1),36));
assert.equal(signalRolling(ends,growth,growth,60).low.start,ends[0]);
const cal=["2018-12-31","2019-01-02","2019-01-31","2019-02-01","2019-02-28","2019-03-01"];
const ctx={panel:{days:cal,columns:{SPY:[0,0,.3,-.2,0,0],AGG:[0,0,0,-.1,0,0]}},from:1,to:5,bp:0,frequency:"monthly",
 menu:{targets:{equal:Object.fromEntries([1,3,5].map(i=>[cal[i],[cal[i-1],{SPY:.5,AGG:.5}]]))}}};
const drift=signalSchedule(ctx,{SPY:.5,AGG:.5},"drift");
assert.deepEqual(drift.fills,[cal[1],cal[3]]);
assert.ok(Math.abs(drift.net.nav-.97)<1e-12);
assert.equal(signalEpisodes(ctx,{SPY:.5,AGG:.5},drift.path).joint,1);
assert.equal(signalAllocations(ctx).filter(r=>r.net).length,6);
assert.deepEqual(signalSchedule(ctx,{SPY:.5,AGG:.5},"drift",.1).fills,[cal[1]]);
assert.throws(()=>signalSchedule(ctx,{SPY:1},"drift",0));
assert.throws(()=>signalEpisodes(ctx,{SPY:1},[1,1,NaN,1,1]));
const variances=[1,4,9,16],diag=variances.map((x,i)=>variances.map((_,j)=>i===j?x:0));
for(const method of ["Minimum variance","Maximum Sharpe","Risk parity"]){
 const expected=variances.map(x=>method==="Risk parity"?1/Math.sqrt(x):1/x);
 const weights=signalSolve(diag,[1,1,1,1],method);
 weights.forEach((v,j)=>assert.ok(Math.abs(v-expected[j]/expected.reduce((a,b)=>a+b))<1e-10));
}
assert.deepEqual(signalSolve(diag,[-1,-2,1,-3],"Maximum Sharpe"),[0,0,1,0]);
assert.throws(()=>signalSolve(diag.map(r=>r.map(()=>1)),[1,2,3,4],"Minimum variance"));
assert.equal(signalAllocationShift({d:["s",{A:1}]},{d:["s",{B:1}]}).mean,1);
assert.deepEqual(signalEstimate({columns:{A:[.1,.2,.9]}},["A"],2,2,.2),signalEstimate({columns:{A:[.1,.2,-.9]}},["A"],2,2,.2));
const asymmetric=diag.map(r=>r.slice());asymmetric[0][1]=.1;
assert.throws(()=>signalSolve(asymmetric,[1,2,3,4],"Minimum variance"),/Asymmetric/);
assert.throws(()=>signalEstimate(market,["A"],63,12.5,.2));
assert.throws(()=>signalOptWalk({...ctx,frequency:"daily"}));
assert.deepEqual(signalSolve(diag,[-1,-3,-4,-5],"Maximum Sharpe"),[1,0,0,0]);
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
{
 const cov=[1,2,4,8].map((v,i)=>[0,1,2,3].map(j=>i===j?v:0));
 const r=signalBound(cov,.4,.5);
 for(const [j,v] of [.4,12/35,6/35,3/35].entries()){
  assert.ok(Math.abs(r.sleeve[j]-v)<1e-9);
  assert.ok(Math.abs(r.weights[j]-(v+[.6,.4,0,0][j])/2)<1e-9);
 }
 assert.ok(Math.abs(r.risk.reduce((a,b)=>a+b)-1)<1e-10);
 assert.deepEqual(signalBound(cov,.25,1).weights,[.25,.25,.25,.25]);
 assert.throws(()=>signalBound(cov,.24,1));
 const d=["2019-12-31","2020-01-02","2020-01-03"];
 const passive=signalFunded({days:d,columns:{SPY:[0,0,.1],AGG:[0,0,0]}},
  {targets:{equal:{[d[1]]:[d[0],{SPY:.5,AGG:.5}]}}},{days:d.slice(1),targets:{[d[1]]:[d[0],{}]}},.4,0);
 assert.deepEqual(passive.orders[d[1]][1],{SPY:.6,AGG:.4});
 const p={days:["2019-12-31","2020-01-02","2020-01-03"],columns:{X:[0,.01,null]}};
 const m={targets:{equal:{"2020-01-02":[p.days[0],{Y:1}]}}};
 assert.deepEqual(signalEligibility(p,m,"X",p.days[1],p.days[2]),{gaps:1,excluded:1,checks:1,first:"2020-01-02 missing membership"});
}
{
 const weights=signalCustom("SPY=50 CASH=50");
 assert.throws(()=>signalCustom("SPY=40 spy=60"));
 const days=["2019-12-31","2020-01-02","2020-01-03"],targets={[days[1]]:[days[0],{SPY:1}]};
 const run={days:days.slice(1),targets,bp:0,valuation:"strict"};
 const result=signalBasket({days,columns:{SPY:[0,0,.1]}},{targets:{equal:targets}},run,weights);
 assert.equal(result.nav,1.05);
 assert.throws(()=>signalBasket({days,columns:{}},{targets:{equal:targets}},run,{X:1}));
 const [shock]=signalShocks(targets);
 assert.equal(shock.change,-.35);
 assert.ok(Math.abs(shock.base+.19)<1e-12);
}
{
 const days=["2019-12-31","2020-01-02","2020-01-03"];
 const targets={[days[1]]:[days[0],{SPY:1}]},menu={targets:{equal:targets}},panel={days,columns:{SPY:[0,0,.1]}};
 const run={days:days.slice(1),targets,bp:5,valuation:"strict"};
 assert.equal(signalBasket(panel,menu,run,{CASH:1}).nav,1);
 assert.throws(()=>signalBasket(panel,menu,{...run,days:[days[1],"2021-01-01"]},{CASH:1}));
 assert.throws(()=>signalShocks({x:["prior",{SPY:.6,X:.4}]}));
}
{
 const menu={targets:{equal:{a:["prior",{A:.5,B:.5}],b:["a",{B:.5,C:.5}]}}};
 const scope=signalSubset(menu,"C, A");
 assert.equal(scope.subset,"A C");
 assert.deepEqual(scope.menu.targets.equal,{a:["prior",{A:1}],b:["a",{C:1}]});
 assert.equal(menu.targets.equal.a[1].A,.5);
 assert.throws(()=>signalSubset(menu,"B b"));
 assert.throws(()=>signalSubset(menu,"C Z"));
 assert.throws(()=>signalRestoreScope({version:3,subset:"C A"},menu));
}
{
 const days=["2019-12-30","2019-12-31","2020-01-02","2020-01-03"];
 const panel={days,columns:{A:[0,.01,0,.01],B:[0,.02,.02,.01],SPY:[0,.01,.01,.01]}};
 const menu={counts:{[days[2]]:2},targets:{equal:{[days[2]]:[days[1],{A:.5,B:.5}]}}};
 const settings={...base,start:days[2],end:days[3],lookback:2,count:2};
 const weight=()=>signalWeightedPlan(panel,menu,settings,.5,2).targets[days[2]][1].A;
 const chosen=signalWeightedPlan(panel,menu,settings,.5,2).decisions[0].selected;
 assert.ok(Math.abs(chosen.find(v=>v.code==="A").weight-7/12)<1e-12);
 const failed=signalResilience(panel,menu,{settings,bp:5,valuation:"strict"},settings,.5,2);
 assert.deepEqual(failed.cases.map(c=>c.cost),[5,15,5,15]);
 assert.equal(failed.floor,null);
 assert.ok(Math.abs(weight()-7/12)<1e-12);
 panel.columns.A[2]=.9;
 assert.ok(Math.abs(weight()-7/12)<1e-12);
 const row=signalResilience(panel,menu,{settings,bp:100,valuation:"strict"},settings,.5,2);
 assert.equal(row.floor,null);
 panel.columns.A[1]=0;
 assert.throws(weight,/Unavailable risk estimate/);
 assert.equal(signalWeightedPlan(panel,menu,settings,0,2).targets[days[2]][1].A,.5);
}
{
 const w=signalMinWeights([[1,0,0],[0,2,0],[0,0,4]],.5);
 for(const [i,v] of [.5,1/3,1/6].entries())assert.ok(Math.abs(w[i]-v)<1e-8);
 assert.throws(()=>signalMinWeights([[1,0],[0,2]],.4));
 assert.throws(()=>signalMinWeights([[1,.2],[.1,1]],.6),/Asymmetric/);
 assert.throws(()=>signalMinWeights([[1,2],[2,1]],.6),/positive definite/);
 assert.throws(()=>signalProfile({share:1.2,window:63,cap:.6}));
}
{
 const plan=w=>({from:2,to:6,targets:{day:["prior",w]}});
 const plans=[plan({A:.5,B:.5}),plan({B:.5,C:.5})];
 assert.deepEqual(signalBlendPlan(plans,.4).targets.day[1],{A:.2,B:.5,C:.3});
 assert.deepEqual(signalBlendPlan([plans[0],{reason:"blocked"}],1).targets.day[1],{A:.5,B:.5});
 assert.throws(()=>signalBlendPlan([plans[0],{reason:"blocked"}],.5));
 assert.throws(()=>signalBlendPlan(plans,-.1));
 assert.throws(()=>signalBlendPlan([plan({A:1.2}),plan({B:.8})],.5),/Invalid sleeve/);
 assert.throws(()=>signalBlendPlan([plans[0]],1),/two sleeves/);
}
{
 const days=Array.from({length:129},(_,i)=>new Date(Date.UTC(2019,0,i+1)).toISOString().slice(0,10));
 const p={days,columns:{SPY:Array(129).fill(.001)}};
 const run={days:days.slice(126),results:[{path:[1,1.1,1.21]},null,{path:[1,1,1]}]};
 const result=signalRegimes(p,run);
 assert.equal(result[0].state,"Up · low vol");
 assert.equal(result[0].n,2);
 p.columns.SPY[128]=-.9;
 assert.deepEqual(signalRegimes(p,run),result);
 p.columns.SPY[126]=-.9;
 assert.match(signalRegimes(p,run)[0].state,/Down/);
 assert.throws(()=>signalPairedPaths({...run,days:[days[0],days[0],days[1]]}),/ordered/);
 assert.equal(signalRegimes({days,columns:{}},run)[0].state,"Unknown");
 assert.equal(signalRegimes({days,columns:{}},run)[0].episodes,1);
}
{
 const days=["2019-12-30","2019-12-31","2020-01-02","2020-01-03"];
 const panel={days,columns:{A:[.04,.02,-.4,.1],B:[-.02,-.03,.1,.1],C:[.03,-.01,.2,.1]}};
 const menu={counts:{[days[2]]:3},targets:{equal:{[days[2]]:[days[1],{A:1/3,B:1/3,C:1/3}]}}};
 const choose=rule=>signalFamilyPlan(panel,menu,{...base,rule,lookback:2,start:days[2],end:days[3]}).decisions[0].selected[0].code;
 assert.equal(choose("reversal"),"B");
 assert.equal(choose("downside"),"A");
 panel.columns.B[2]=-.9;
 assert.equal(choose("reversal"),"B");
}

{
 const panel={days:["2020-01-02","2020-01-03","2020-01-06"],columns:{SPY:[0,.1,0],X:[0,-.1,.2]}};
 const plan={from:0,to:2,targets:{"2020-01-02":["2019-12-31",{SPY:.5,X:.5}]}};
 const mixes=signalFundedGuide(panel,plan,5);
 for(const {share,net} of mixes){
  const expected=((1-share/2)*1.1+share/2*.9*1.2)/1.0005;
  assert.ok(Math.abs(net.nav-expected)<1e-12);
 }
 assert.deepEqual(signalGuideDifferences({fee_bp:1,start:"a"},{fee_bp:2,start:"b"}),["fee_bp","start"]);
}
{
 const d={fill:"2020-02-03",signal:"2020-01-31",selected:[{code:"A",rank:1}],eligible:1,valid:1};
 const plan={decisions:[d],targets:{[d.fill]:[d.signal,{A:1}]},equal:{[d.fill]:[d.signal,{A:1}]}};
 assert.deepEqual(signalDatedPeers(plan,["A","B"])[0].absent,["B"]);
 assert.deepEqual(signalGuideRotation(plan)[0].entries,["A"]);
 d.valid=0;
 assert.throws(()=>signalDatedPeers(plan),/reconcile/);
 plan.targets[d.fill][1]={A:1.1,B:-.1};
 assert.throws(()=>signalGuideRotation(plan),/targets/);
 assert.throws(()=>signalFundedGuide({},plan,5),/Invalid funded/);
 assert.deepEqual(signalGuideDifferences({sessions:"a,b,c"},{sessions:"a,c"}),["sessions"]);
}
{
 const panel={days:["2019-12-31","2020-01-02","2020-01-03"],columns:{SPY:[0,-.25,.5]}};
 const plan={from:0,to:2,targets:{"2019-12-31":["2019-12-30",{SPY:1}]}};
 for(const mix of signalFundedGuide(panel,plan,95)){
  assert.equal(mix.exposure.low,1);
  assert.equal(mix.recovery.trough,"2020-01-02");
  assert.equal(mix.recovery.recovered,"2020-01-03");
  assert.equal(mix.recovery.elapsed,1);
  assert.equal(mix.costs.high,100);
  assert.ok(Math.abs(mix.costs.stress-1.125/1.01)<1e-12);
  assert.ok(Math.abs(mix.years[1].change-.125)<1e-12);
  assert.ok(Math.abs(mix.years.reduce((v,r)=>v*(1+r.change),1)-mix.net.nav)<1e-12);
 }
}
{
 const days=["2019-12-31","2020-01-02","2020-01-03"];
 const e=signalFundRecovery({days,columns:{}},{from:0,to:2},[1,.8,.9],{drawdown:.2});
 assert.deepEqual([e.fall,e.elapsed,e.total,e.recovered],[1,1,2,null]);
 assert.throws(()=>signalFundYears(days.slice().reverse(),[1,1,1]),/annual/);
 assert.throws(()=>signalFundYears(days,[1,NaN,1]),/annual/);
 assert.deepEqual(signalFundExposure({b:["a",{Y:.5,X:.5}],a:["0",{A:.5,B:.5}]}).tied,["A","B"]);
}
{
 const panel={days:["2020-01-02","2020-01-03"],columns:{SPY:[0,.1],X:[0,-.2]}};
 const targets={"2020-01-02":["2019-12-31",{X:1}],"2020-01-03":["2020-01-02",{SPY:1}]};
 const plan={from:0,to:1,targets,equal:targets};
 const [chosen,control,spy]=signalFundControl(panel,plan,signalCustomShare(37.5),5);
 assert.equal(chosen.nav,control.nav);
 assert.ok(Math.abs(spy.nav-1.1/1.0005)<1e-12);
 assert.ok(Math.abs(chosen.ledger[1].sells-.375*.8/1.0005)<1e-12);
 assert.throws(()=>signalCustomShare(NaN));
 assert.throws(()=>signalCustomShare(-1));
}
{
 const panel={days:["2020-01-02","2020-01-03"],columns:{SPY:[0,.05],X:[0,-.01]}};
 const targets={"2020-01-02":["2019-12-31",{X:1}]};
 const plan={from:0,to:1,targets,equal:targets};
 for(const share of [0,1])assert.equal(signalFundControl(panel,plan,share,100).length,3);
 assert.throws(()=>signalFundControl(panel,{...plan,equal:{}},.5,5),/matching/);
 assert.throws(()=>signalFundControl(panel,{...plan,equal:{"2020-01-02":["2019-12-31",{X:.9,SPY:.1}]}},.5,5),/equal-weight/);
 assert.throws(()=>signalFundOrders({a:["0",{X:.1}]},"a",0),/source/);
 assert.throws(()=>signalFundLedger({...panel,offset:0},targets,[1,1],{nav:1,fees:0,turnover:0},0),/value differs/);
}
{
 const panel={days:["2020-01-02","2020-01-03"],columns:{SPY:[0,.1],X:[0,-.1]}};
 const targets={"2020-01-02":["2019-12-31",{X:1}]};
 const plan={from:0,to:1,targets,equal:targets};
 const accounts=signalFundControl(panel,plan,.5,5);
 const [a]=accounts;
 assert.throws(()=>signalFundProfit(panel,plan,.5,{...a,fees:a.fees+.01}),/fees/);
 assert.throws(()=>signalFundProfit(panel,plan,.5,{...a,ledger:a.ledger.concat(a.ledger)}),/fees/);
 assert.equal(signalFundEdge(panel,plan,.5,[a,a,{reason:"blocked"}]).net,0);
}
{
 assert.equal(signalBasketKey("spy, GLD"),"list:GLD SPY");
 assert.throws(()=>signalBasketKey("SPY spy"));
 const targets={a:["0",{X:1}],b:["a",{Y:1}],c:["b",{X:1}]};
 assert.deepEqual(signalPeerIndex({targets:{equal:targets}})[0],{code:"X",first:"a",last:"c",count:2,total:3,gaps:["b"]});
 const panel={days:["2020-01-02","2020-01-03"],columns:{SPY:[0,0],X:[0,.2],Y:[0,-.1]}};
 const plan={from:0,to:1,targets:{"2020-01-02":["2019-12-31",{X:1}]},equal:{"2020-01-02":["2019-12-31",{X:.5,Y:.5}]}};
 const rows=signalFundRelative(panel,plan,1,signalFundControl(panel,plan,1,0));
 assert.ok(Math.abs(rows.find(r=>r.code==="Y").change-.05)<1e-12);
}
{
 const panel={days:["2020-01-02","2020-01-03"],columns:{SPY:[0,.1]}};
 const targets={"2020-01-02":["2019-12-31",{SPY:1}]};
 const plan={from:0,to:1,targets,equal:targets};
 const [selected,equal]=signalFundControl(panel,plan,.5,5);
 assert.throws(()=>signalFundRelative(panel,plan,.5,[selected,{...equal,fees:1}]),/differs/);
 assert.throws(()=>signalBasketKey(Array.from({length:101},(_,i)=>"X"+i).join(" ")));
}
{
 const menu={targets:{equal:{a:["0",{X:1}],b:["a",{Y:1}],c:["b",{X:1}]}}};
 const index=signalPeerIndex(menu);
 assert.deepEqual(signalPeerMonth(index,menu,"X","b"),[]);
 assert.deepEqual(signalPeerChanges(menu)[1],{day:"b",count:1,entered:["Y"],left:["X"]});
}
assert.deepEqual(signalPeerChanges({targets:{equal:{a:["0",{}],b:["a",{}]}}}),[{day:"a",entered:[],left:[],count:0}]);
assert.throws(()=>signalWindowKey("EFA SPY",2017,2020));
assert.throws(()=>signalWindowKey("EFA SPY",2011,2021));
assert.equal(signalBasketList(signalWindowKey("SPY EFA",2014,2019)),"EFA SPY");
{
 const panel={days:["2020-01-02","2020-01-03","2020-01-06"],columns:{SPY:[0,.1,-.1],X:[0,-.02,.02]}};
 const targets={"2020-01-02":["2019-12-31",{X:1}]};
 const plan={from:0,to:2,targets,equal:targets};
 const [account]=signalFundControl(panel,plan,.5,5);
 const risk=signalFundRisk(panel,plan,.5,account);
 assert.throws(()=>signalFundRisk(panel,plan,.5,{...account,volatility:NaN}),/match/);
 assert.throws(()=>signalFundRisk(panel,plan,.5,{...account,ledger:account.ledger.concat(account.ledger)}),/match/);
 assert.ok(risk.find(r=>r.code==="X").fraction<0);
 assert.ok(Math.abs(risk.reduce((s,r)=>s+r.contribution,0)-account.volatility)<1e-10);
 const menu={requested:["X","Y"],targets:{equal:{"2020-01-06":["2020-01-03",{X:1}]}}};
 panel.columns.X[0]=null;
 const [reason]=signalFirstShortfall(panel,menu,[{first:"2020-01-06",lookback:2,count:1}]);
 assert.deepEqual(reason.absent,["Y"]);
 assert.deepEqual(reason.missing,["X · 2020-01-02"]);
}
{
 const result=signalRollingEdges(["a","b","c"],[1,1.1,.99],[1,1,1],1);
 assert.equal(result.count,2);
 assert.equal(result.winRate,.5);
 assert.equal(result.start,"b");
 assert.ok(Math.abs(result.worst+.1)<1e-12);
 assert.deepEqual(signalLimitBreaches({drawdown:.1,volatility:.2},{drawdown:10,volatility:19,turnover:""}),["volatility"]);
}
{
 const edge=signalRollingEdges(["a","b","c"],[1,1.1,.99],[1,1,1.01],1);
 assert.ok(Math.abs(edge.selectedReturn+.1)<1e-12&&Math.abs(edge.benchmarkReturn-.01)<1e-12);
 assert.throws(()=>signalRollingEdges(["a","a"],[1,1],[1,1],1));
 assert.deepEqual(signalLimitBreaches({turnover:1.5},{turnover:150}),[]);
}
{
 const panel={days:["2020-01-02","2020-01-03","2020-01-06"],columns:{SPY:[0,.1,-.2],X:[0,-.3,.5]}};
 const targets={"2020-01-02":["2019-12-31",{X:1}]};
 const plan={from:0,to:2,targets,equal:targets};
 const h=signalFundDaily(panel,plan,.5,0),periods=signalFundIntervals(panel,plan,h);
 assert.equal(periods[0].trough,"2020-01-03");
 assert.ok(Math.abs(periods[0].returns[2]-.1)<1e-12);
 assert.ok(Math.abs(signalFundLoss(h.sessions,periods[0])[0].impact+.15)<1e-12);
 assert.ok(Math.abs(signalFundDrift(h.sessions).find(r=>r.code==="X").weight-.35/.9)<1e-12);
 const fees=signalFundDaily(panel,plan,.5,10);
 assert.ok(signalFundLoss(fees.sessions,signalFundIntervals(panel,plan,fees)[0]).some(v=>v.fee>0));
}
{
 const panel={days:["2020-01-02","2020-01-03","2020-01-06"],columns:{SPY:[0,-.1,.15],X:[0,.05,-.2]}};
 const targets={"2020-01-02":["2019-12-31",{X:1}]};
 const plan={from:0,to:2,targets,equal:targets};
 const h=signalFundDaily(panel,plan,1,0),v=signalFundIntervals(panel,plan,h)[2];
 assert.ok(Math.abs(signalFundLoss(h.sessions,v)[0].impact-.05)<1e-12);
 assert.throws(()=>signalFundLoss(h.sessions,{...v,low:2}),/dates/);
}
{
 const cap=signalSizeCapture(["2020-01-02","2020-01-31","2020-02-28"],[1,1.05,1.1025],[1,1.1,.99]);
 assert.ok(Math.abs(cap.up.ratio-.5)<1e-12&&Math.abs(cap.down.ratio+.5)<1e-12);
 assert.equal(signalSizeCapture(["2020-01-02"],[1],[1]).up.ratio,null);
 assert.equal(signalSizeLimits({net:{drawdown:.2},largest:.5},{drawdown:20,largest:49}),"ETF weight");
 const n={nav:1,drawdown:.2};
 assert.equal(signalSizeStress(null,null,null,100,n,n).delta,0);
}
{
 assert.throws(()=>signalSizeCapture(["2019-01-31","2019-03-01"],[1,1],[1,1]),/calendar/);
 assert.equal(signalSizeCapture(["2019-01-31"],[1],[1]).flat,1);
 assert.match(signalSizeLimits({net:{},equal:{reason:"gap"}},{drawdown:20}),/blocked/);
 assert.throws(()=>signalSizeLimits({net:{}},{largest:101}),/limit/);
}
{
 const panel={days:["2020-01-02","2020-01-03","2020-01-06"],columns:{SPY:[0,.1,-.2],X:[0,-.3,.5]}};
 const targets={"2020-01-02":["2019-12-31",{X:1}]};
 const plan={from:0,to:2,targets,equal:targets};
 const delay=signalSizeDelay(panel,plan);
 assert.equal(delay.targets["2020-01-03"][0],"2019-12-31");
 assert.equal(signalSizePair(delay.sample,delay.targets,delay.equal,1,0).nav,1.5);
 targets["2020-01-06"]=["2020-01-03",{SPY:1}];
 assert.match(signalSizeDelay(panel,plan).reason,/outside/);
 const entry=signalSizeDelay(panel,plan,true);
 assert.equal(signalSizePair(entry.sample,entry.targets,entry.equal,0,0).nav,.8);
}

{
 assert.throws(()=>signalGuideGrid("monthly","21,63","2","momentum"),/one lookback/);
 assert.throws(()=>signalFixedConfig({fixed:"other"}),/Fixed rules/);
 const days=["2020-01-02","2020-01-03","2020-01-06"];
 const panel={days,columns:{A:[0,.2,0],B:[0,0,.5],SPY:[0,0,0]}};
 const plan={from:0,to:2,targets:{[days[0]]:["2019-12-31",{A:1}],[days[1]]:[days[0],{B:1}]},
  equal:{[days[0]]:["2019-12-31",{A:.5,B:.5}],[days[1]]:[days[0],{A:.5,B:.5}]}};
 assert.ok(Math.abs(signalFundHold(panel,plan,1,5).nav-1.35/1.0005)<1e-12);
 const history=signalFundDaily(panel,plan,.5,0);
 assert.equal(signalFundBreadth(history.sessions).low.day,days[2]);
 const trades=signalTradeRows(history);
 assert.deepEqual(trades.slice(0,2).map(t=>t.delta),[.5,.5]);
 assert.equal(trades.find(t=>t.delta<0).delta,-.6);
 assert.throws(()=>signalTradeCSV(trades,"=bad"),/ID/);
 assert.throws(()=>signalTradeCSV([{...trades[0],fee:NaN}],"a".repeat(64)),/export/);
 assert.throws(()=>signalFundBreadth([{holdings:[{code:"A",weight:.5},{code:"A",weight:.5}]}]),/combined/);
 const broken=structuredClone(history);
 broken.sessions[0].flows.get("A").fee=NaN;
 assert.throws(()=>signalTradeRows(broken),/fee/);
 assert.equal(signalFundHold(panel,plan,0,0).nav,1);
 panel.columns.A[2]=NaN;
 assert.match(signalFundHold(panel,plan,1,5).reason,/A 2020-01-06/);
 history.accounts[0].ledger[1].sells=0;
 assert.throws(()=>signalTradeRows(history),/ledger/);
 panel.columns.A[2]=null;
 assert.ok(signalFundHold(panel,plan,1,5).reason);
}

{
 const a={model:"Fixed · Momentum",id:"abc",share:.375,selected:{cagr:.04,drawdown:.12},equal:{reason:"gap"}};
 const b={...a,id:"def",model:"Reversal",selected:{cagr:.02,drawdown:.03}};
 const rows=[a,b];
 assert.deepEqual(signalGroupView(rows,"drawdown",""),[b,a]);
 assert.deepEqual(signalGroupView(rows,"cagr","momentum"),[a]);
 assert.deepEqual(signalGroupView(rows,"added","37.50%"),rows);
 assert.deepEqual(signalGroupView(rows,"added","37.5%"),rows);
 assert.deepEqual(signalGroupView(rows,"added","7.5%"),[]);
 assert.throws(()=>signalGroupCSV(rows),/Incomplete/);
 assert.throws(()=>signalGroupCSV([a,a]),/distinct/);
 assert.throws(()=>signalGroupView([a,{...b,fee_bp:3}],"added",""),/differ/);
 assert.throws(()=>signalGroupView(rows,"turnover",""),/metric/);
 assert.deepEqual(rows,[a,b]);
}
