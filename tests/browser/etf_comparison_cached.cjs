// Opt-in. Saves a single paired experiment to the local Studio supplied on the command line.
"use strict";
const {chromium}=require("playwright"), assert=require("node:assert/strict");
(async()=>{
 const url=new URL(process.argv[2]);
 assert.equal(url.origin,"http://127.0.0.1:"+url.port);
 const browser=await chromium.launch({channel:"chrome"});
 try{
  const p=await browser.newPage({viewport:{width:1360,height:900}});
  const errors=[];
  p.on("pageerror",e=>errors.push(e.message));
  p.setDefaultTimeout(90000);
  await p.goto(url.href);
  await p.click("#frozen");
  await p.click("#whole");
  assert.equal(await p.innerText("#count"),"1163 selected");
  await p.fill("#top_n","20");
  await p.fill("#name","Top 20 · 40% asset / 10% flagged / 0.90 correlation");
  await p.check("#compare");
  await p.fill("#asset_cap","40");
  await p.fill("#flagged_cap","10");
  await p.selectOption("#correlation","90");
  await p.click("#run");
  await p.waitForSelector("#analysis");
  const receipt=await p.textContent("#receipt");
  assert.match(receipt,/^[a-f0-9]{64}/);
  const ranks=await p.innerText("#rankings");
  assert.match(ranks,/16.78%/);
  assert.match(ranks,/71.05%/);
  assert.equal(await p.locator("#rankings tr").count(),3);
  assert.equal(await p.locator("#concentration tr").count(),60);
  assert.equal(await p.locator("#evidence tr").count(),1163);
  assert.ok(await p.locator("#losses tr").count()>0);
  await p.setViewportSize({width:390,height:844});
  await p.reload();
  await p.locator("#library button").filter({hasText:receipt.slice(0,10)}).click();
  await p.waitForSelector("#analysis");
  assert.equal(await p.textContent("#receipt"),receipt);
  assert.equal(await p.innerText("#rankings"),ranks);
  assert.equal(await p.inputValue("#asset_cap"),"40");
  assert.equal(await p.inputValue("#flagged_cap"),"10");
  assert.equal(await p.inputValue("#correlation"),"90");
  for(const summary of await p.locator("#analysis summary").all())await summary.click();
  assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  assert.deepEqual(errors,[]);
  console.log(receipt.slice(0,10),ranks,await p.innerText("#riskNote"));
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
