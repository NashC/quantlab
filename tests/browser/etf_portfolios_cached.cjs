// Opt-in. Creates two saved portfolio experiments and compares them after reload.
"use strict";
const {chromium}=require("playwright"),assert=require("node:assert/strict");
(async()=>{
 const url=new URL(process.argv[2]);
 assert.equal(url.origin,"http://127.0.0.1:"+url.port);
 const browser=await chromium.launch({channel:"chrome"});
 try{
  const p=await browser.newPage({viewport:{width:1360,height:920}});
  p.setDefaultTimeout(45000);
  const errors=[],keys=[];
  p.on("pageerror",e=>errors.push(e.message));
  await p.goto(url.href);
  await p.click("#ten_year");await p.click("#whole");
  await p.fill("#top_n","20");
  for(const method of ["fixed","trend","min_variance","risk_parity"]){
   await p.selectOption("#coreMethod",method);
   await p.fill("#name","611 ETFs · "+method+" core · 30% momentum");
   await p.click("#run");
   await p.waitForSelector("#mixView");
   assert.equal(await p.locator("#mixRows tr").count(),3);
   keys.push((await p.textContent("#receipt")).slice(0,10));
  }
  await p.setViewportSize({width:390,height:844});
  await p.reload();
  for(const k of keys)await p.locator('#library input[aria-label$="'+k+'"]').check();
  await p.click("#compareSaved");
  await p.waitForSelector("#savedView");
  assert.match(await p.innerText("#savedNote"),/Same dates/);
  assert.equal(await p.locator("#savedRows tr").count(),4);
  console.log(await p.innerText("#savedRows"));
  await p.selectOption("#savedMode","drawdown");
  assert.match(await p.innerText("#savedValues"),/%/);
  assert.ok(await p.locator("#allocRows tr").count()>=4);
  await p.locator("#library button").filter({hasText:keys[3]}).click();
  await p.waitForSelector("#mixView");
  await p.selectOption("#chartMode","drawdown");
  assert.match(await p.innerText("#values"),/%/);
  await p.click("#allocations summary");
  await p.waitForSelector("#bars div:nth-child(3)");
  assert.ok(await p.locator("#bars div").count()>2);
  await p.click("#robust");
  await p.waitForSelector("#robustView");
  assert.equal(await p.locator("#widthRows tr").count(),3);
  assert.equal(await p.locator("#regimeRows tr").count(),2);
  assert.equal(await p.locator("#yearRows tr").count(),10);
  console.log(await p.innerText("#widthRows"));
  await p.locator("#library button").filter({hasText:keys[1]}).click();
  await p.waitForFunction(()=>document.querySelector("#coreMethod").value==="trend");
  assert.equal(await p.inputValue("#coreMethod"),"trend");
  assert.equal(await p.inputValue("#mixPct"),"30");
  assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  assert.deepEqual(errors,[]);
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
