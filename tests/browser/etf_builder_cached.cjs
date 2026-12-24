// Run against an isolated ten-year sample and disposable experiment library.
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
  await p.check("#build");
  await p.selectOption("#entryRule","both");
  await p.fill("#exitDD","20");await p.fill("#volTarget","15");
  await p.click("#run");
  await p.waitForSelector("#builderNote");
  const key=(await p.textContent("#receipt")).slice(0,10);
  await p.click("#attribute");await p.waitForSelector("#attributionView");
  assert.ok(await p.locator("#fundRows tr").count()>20);
  const net=await p.innerText("#netNote");
  await p.click("#batch");
  await p.waitForSelector("#batchView",{timeout:120000});
  const ids=await p.locator("#batchRows td:last-child").allTextContents();
  assert.equal(new Set(ids).size,6);
  for(const id of ids)assert.match(id,/^[0-9a-f]{10}$/);
  console.log(await p.innerText("#batchRows"),net);
  await p.setViewportSize({width:390,height:844});await p.reload();
  await p.locator("#library button").filter({hasText:key}).click();
  await p.waitForSelector("#builderNote");
  assert.equal(await p.inputValue("#entryRule"),"both");
  assert.equal(await p.inputValue("#volTarget"),"15");
  await p.click("#attribute");await p.waitForSelector("#attributionView");
  assert.equal(await p.innerText("#netNote"),net);
  assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  assert.deepEqual(errors,[]);
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
