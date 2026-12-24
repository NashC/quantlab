"use strict";
const {chromium}=require("playwright"),assert=require("node:assert/strict");
(async()=>{
 const b=await chromium.launch({channel:"chrome"});
 try{
  const p=await b.newPage({viewport:{width:390,height:844}});
  const requests=[],errors=[];
  p.on("request",r=>requests.push(r.url()));
  p.on("pageerror",e=>errors.push(e.message));
  await p.setContent('<section></section>');
  await p.addScriptTag({path:"src/quantlab/etf_decision.js"});
  await p.evaluate(()=>{
   window.update=mountDecision(document.querySelector("section"));
   window.data={baseline:{cagr:.08,drawdown:.3},weight:25,name:"<img src=bad>",
    funded:{cagr:.07,drawdown:.22,volatility:.16,turnover:2.1,cost:5,largest:.25}};
   update(data);
  });
  const status=()=>p.textContent("#decisionStatus");
  assert.match(await status(),/Set your own/);
  assert.equal(await p.locator("img").count(),0);
  for(const [id,value] of Object.entries({Growth:-1,Drawdown:8,Volatility:16,Turnover:210,Fees:5,Largest:25}))
   await p.fill("#decision"+id,String(value));
  assert.match(await status(),/^6 met/);
  await p.fill("#decisionGrowth","0");
  await p.fill("#decisionFees","-1");
  assert.match(await status(),/^4 met · 1 outside limit · 0 unavailable · 1 invalid/);
  await p.fill("#decisionFees","0");
  await p.evaluate(()=>update({...data,funded:{...data.funded,cost:null,turnover:null,largest:null}}));
  assert.match(await status(),/^2 met · 1 outside limit · 3 unavailable/);
  await p.click("#decisionReset");
  assert.match(await status(),/Set your own/);
  await p.evaluate(()=>update(null));
  assert.ok(await p.isHidden("section"));
  assert.equal(await status(),"");
  assert.deepEqual(errors,[]);
  assert.deepEqual(requests,[]);
 }finally{await b.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
