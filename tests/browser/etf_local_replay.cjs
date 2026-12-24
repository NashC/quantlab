"use strict";
const fs=require("node:fs"), assert=require("node:assert/strict");
for(const module of ["cost","orders","coverage"])require("../../src/quantlab/etf_local_"+module+".js");
const pack=JSON.parse(fs.readFileSync(process.argv[2],"utf8"));
const [header,...lines]=fs.readFileSync(process.argv[3],"utf8").trim().split(/\r?\n/);
let blocked=0,error=0;
for(const line of lines){
 const cells=line.split(","),r=Object.fromEntries(header.split(",").map((k,i)=>[k,cells[i]]));
 const m=pack.menus[r.menu],p=pack.panels[m.period];
 const actual=replayTargets(p,m.targets[r.model],r.valuation,+r.fee_bp);
 if(r.reason){assert.ok(actual.reason);blocked++;continue;}
 assert.ok(!actual.reason,actual.reason);
 for(const k of ["cagr","drawdown","turnover","volatility"]){
  const diff=Math.abs(+r[k]-actual[k]);error=Math.max(error,diff);
  assert.ok(diff<1e-9,JSON.stringify([r.menu,r.model,r.valuation,k,r[k],actual[k]]));
 }
}
assert.equal(lines.length,420);assert.equal(blocked,58);
for(const menu of Object.values(pack.menus)){
 const p=pack.panels[menu.period];
 for(const [day,risk] of Object.entries(menu.risk)){
  assert.equal(Object.keys(risk).length,5);
  for(const [arm,[target,fraction]] of Object.entries(risk)){
   assert.ok(target>=0&&fraction>=0&&fraction<=1);
   const [signal,weights]=menu.targets[arm][day];
   assert.ok(signal<day);
   assert.ok(Math.abs(Object.values(weights).reduce((a,b)=>a+b,0)-1)<1e-9);
  }
 }
 assert.throws(()=>replayTargets(p,menu.targets.SPY,"strict",101));
}
console.log(lines.length,"reference comparisons,",blocked,"blocked, worst numerical error",error);
