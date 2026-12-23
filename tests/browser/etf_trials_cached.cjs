// Opt-in. Saves and replays the ten-year ETF trial on a loopback Studio.
"use strict";
const {chromium}=require("playwright"),assert=require("node:assert/strict");
(async()=>{
 const url=new URL(process.argv[2]);
 assert.equal(url.origin,"http://127.0.0.1:"+url.port);
 const browser=await chromium.launch({channel:"chrome"});
 try{
  const p=await browser.newPage({viewport:{width:1360,height:920}});
  p.setDefaultTimeout(60000);
  const errors=[];
  p.on("pageerror",e=>errors.push(e.message));
  await p.goto(url.href);
  await p.click("#ten_year");await p.click("#whole");
  assert.equal(await p.innerText("#count"),"611 selected");
  await p.fill("#top_n","20");
  await p.selectOption("#rule","both");
  await p.click("#exampleLimits");
  await p.fill("#name","2016–25 · 200-session trend and absolute momentum");
  await p.click("#run");
  await p.waitForSelector("#trialView");
  const key=(await p.textContent("#receipt")).slice(0,10);
  assert.match(key,/^[a-f0-9]{10}$/);
  const summary=await p.innerText("#trialRows");
  assert.match(summary,/7.66%/);
  assert.equal(await p.locator("#walkRows tr").count(),8);
  assert.match(await p.innerText("#walkNote"),/2 of 8 test years beat SPY/);
  assert.ok(await p.locator("#datedRows tr").count()>=107);
  assert.equal(await p.locator("#annualRows tr").count(),8);
  assert.equal(await p.locator("#executionRows tr").count(),3);
  const executed=await p.innerText("#executionRows");
  await p.setViewportSize({width:390,height:844});
  await p.reload();
  await p.locator("#library button").filter({hasText:key}).click();
  await p.waitForSelector("#trialView");
  assert.equal(await p.innerText("#trialRows"),summary);
  assert.equal(await p.inputValue("#rule"),"both");
  assert.equal(await p.inputValue("#periodN"),"200");
  assert.equal(await p.inputValue("#asset_cap"),"40");
  assert.equal(await p.innerText("#executionRows"),executed);
  for(const summary of await p.locator("#trialView summary").all())await summary.click();
  assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  console.log(key,await p.innerText("#walkRows"));
  await p.selectOption("#rule","off");
  assert.ok(await p.isEnabled("#ranking"));
  assert.ok(await p.isHidden("#results"));
  assert.deepEqual(errors,[]);
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
