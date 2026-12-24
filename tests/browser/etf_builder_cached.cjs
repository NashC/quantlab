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
  if(process.argv[3]){
   await p.setInputFiles("#sectorFile",process.argv[3]);
   await p.waitForSelector("#sectorView");
   assert.equal(await p.locator("#sectorRows tr").count(),5);
   assert.equal(await p.locator("#sectorGroup option").count(),6);
   await p.selectOption("#sectorGroup",{index:5});
   assert.match(await p.innerText("#sectorRows"),/momentum/);
  }
  await p.click("#ten_year");await p.click("#whole");
  await p.fill("#end","2020-12-31");
  await p.fill("#top_n","20");
  await p.check("#build");
  await p.check("#useCaps");
  await p.fill("#asset_cap","40");await p.fill("#flagged_cap","10");
  await p.selectOption("#correlation","90");
  await p.fill("#min_dollar_volume","1000000");
  await p.fill("#cash_pct","10");
  await p.fill("#max_volatility","60");
  await p.selectOption("#entryRule","both");
  await p.fill("#exitDD","20");await p.fill("#volTarget","15");
  await p.click("#run");
  await p.waitForSelector("#builderNote");
  const key=(await p.textContent("#receipt")).slice(0,10);
  await p.click("#combinations");await p.waitForSelector("#comboView");
  assert.equal(await p.locator("#comboRows tr").count(),10);
  assert.match(await p.innerText("#comboRows"),/60% SPY/);
  const posted=[];
  p.on("request",r=>{if(r.method()==="POST")posted.push(r.postDataJSON());});
  await p.setInputFiles("#holdingsFile",{name:"private.csv",mimeType:"text/csv",
   buffer:Buffer.from("as_of,symbol,market_value\n2020-12-31,SPY,4567.89\n2020-12-31,CASH,100")});
  await p.waitForSelector("#holdingsView");
  await p.click("#impactOpen");await p.waitForSelector("#impactRows tr");
  await p.fill("#impactPct","0");
  assert.match(await p.innerText("#impactNote"),/Ending change .0.00/);
  await p.fill("#impactPct","100");
  assert.equal(await p.locator("#impactRows tr:last-child td:nth-child(2)").innerText(),
               await p.locator("#metrics tr:first-child td:nth-child(2)").innerText());
  assert.match(await p.innerText("#holdingsCoverage"),/1 of 1/);
  assert.equal(await p.locator("#comboRows button").count(),7);
  for(const i of [0,1,2,3,4,5,9]){
   const tr=p.locator("#comboRows tr").nth(i);
   await tr.locator("button").click();
   const name=await tr.locator("th").innerText();
   await p.waitForFunction(n=>document.querySelector("#impactCandidate").value===n,name);
   assert.equal(await p.locator("#impactRows tr:last-child td:nth-child(2)").innerText(),
                await tr.locator("td").first().innerText());
   assert.match(await p.innerText("#sleeveRisk"),/Entry overlap/);
  }
  await p.fill("#impactPct","20");
  await p.click("#keepScenario");
  await p.fill("#impactPct","40");
  await p.click("#keepScenario");
  await p.click("#keepScenario");
  assert.equal(await p.locator("#scenarioTable thead th").count(),4);
  assert.match(await p.innerText("#diversification"),/Daily correlation/);
  await p.locator("#scenarioTable button").first().click();
  assert.equal(await p.locator("#scenarioTable thead th").count(),3);
  if(process.argv[4]){
   await p.setInputFiles("#historyFiles",["LEADERBOARD.csv","classes_paths.csv"].map(s=>process.argv[4]+"/"+s));
   await p.waitForSelector("#historyView");
   await p.selectOption("#historyPath","Equity|equal|5|strict");
   await p.click("#historyFund");
   await p.waitForSelector("#historyBasis");
   assert.match(await p.innerText("#historyBasis"),/rebased/);
   await p.fill("#impactPct","100");
   assert.equal(await p.locator("#impactRows tr:last-child td:last-child").innerText(),"—");
   await p.click("#keepScenario");
   await p.click("#historyClear");
   assert.ok(await p.locator("#scenarioTable").isHidden());
  }
  assert.equal(posted.length,1);
  assert.deepEqual(Object.keys(posted[0]).sort(),["action","id"]);
  assert.equal(posted[0].action,"impact");
  await p.click("#holdingsClear");
  assert.equal(await p.locator("#impactRows tr").count(),0);
  await p.click("#attribute");await p.waitForSelector("#attributionView");
  assert.ok(await p.locator("#fundRows tr").count()>20);
  await p.click("#relativeView summary");
  assert.match(await p.innerText("#relativeNote"),/Strategy minus SPY/);
  assert.ok(await p.locator("#relativeRows tr").count()>20);
  const net=await p.innerText("#netNote");
  await p.click("#forwardGrid");
  await p.waitForSelector("#forwardView",{timeout:120000});
  assert.equal(await p.locator("#forwardRows tr").count(),3);
  assert.equal(await p.locator("#continuousRows tr").count(),4);
  assert.equal(await p.locator("#lagRows tr").count(),3);
  assert.equal(await p.locator("#switchRows tr").count(),2);
  const continuous=await p.innerText("#continuousRows");
  console.log(await p.innerText("#forwardTime"),continuous);
  assert.match(continuous,/SPY/);
  await p.click("#batch");
  await p.waitForSelector("#batchView",{timeout:120000});
  assert.match(await p.innerText("#gridSummary"),/Median CAGR/);
  console.log(await p.innerText("#gridSummary"));
  const ids=await p.locator("#batchRows td:last-child").allTextContents();
  assert.equal(new Set(ids).size,6);
  for(const id of ids)assert.match(id,/^[0-9a-f]{10}$/);
  console.log(await p.innerText("#batchRows"),net);
  await p.setViewportSize({width:390,height:844});await p.reload();
  await p.locator("#library button").filter({hasText:key}).click();
  await p.waitForSelector("#builderNote");
  assert.equal(await p.inputValue("#entryRule"),"both");
  assert.ok(await p.isChecked("#useCaps"));
  assert.equal(await p.inputValue("#correlation"),"90");
  assert.equal(await p.inputValue("#cash_pct"),"10");
  assert.equal(await p.inputValue("#max_volatility"),"60");
  assert.equal(await p.inputValue("#min_dollar_volume"),"1000000");
  assert.equal(await p.inputValue("#volTarget"),"15");
  await p.click("#attribute");await p.waitForSelector("#attributionView");
  assert.equal(await p.innerText("#netNote"),net);
  await p.click("#forwardGrid");
  await p.waitForSelector("#forwardView",{timeout:120000});
  assert.equal(await p.innerText("#continuousRows"),continuous);
  assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  assert.deepEqual(errors,[]);
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
