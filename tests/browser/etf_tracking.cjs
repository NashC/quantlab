"use strict";
const {chromium}=require("playwright"),assert=require("node:assert/strict");
(async()=>{
 const browser=await chromium.launch({channel:"chrome"});
 try{
  const page=await browser.newPage({viewport:{width:390,height:844}});
  const requests=[];
  page.on("request",r=>requests.push(r.url()));
  page.setDefaultTimeout(4000);
  await page.setContent("<section></section>");
  await page.addScriptTag({path:"src/quantlab/etf_tracking.js"});
  await page.evaluate(()=>mountTracking(document.querySelector("section")));
  async function load(rows){
   await page.setInputFiles("#trackingFile",{name:"test.csv",mimeType:"text/csv",
     buffer:Buffer.from("date,type,amount\n"+rows.join("\n"))});
   await page.waitForFunction(()=>!document.querySelector("#trackingStatus").textContent.startsWith("Reading"));
  }
  const valid=["2020-01-01,value,1000","2020-01-02,buy,200","2020-01-03,fee,10",
   "2020-01-03,deposit,500","2020-01-03,value,1600","2020-01-06,value,1240",
   "2020-01-06,withdrawal,200","2020-01-06,sell,300","2020-01-06,dividend,30"];
  await load(valid.slice().reverse());
  // 1.1 * .9 = .99. Net investment gain is 1240 - 1000 - 300.
  assert.match(await page.textContent("#trackingStatus"),/Longest gap 3 days/);
  assert.match(await page.textContent("#trackingSummary"),/return -1\.00%.*drawdown -10\.00%.*-6\.00%.*30\.00%.*1\.00%/);
  assert.deepEqual(await page.locator("#trackingRows tr").first().locator("td").allTextContents(),
    ["2020-01-03","50.00%","20.00%","0.00%","1.00%","10.00%","10.00%"]);
  await page.click("#trackingClear");
  assert.equal(await page.textContent("#trackingSummary"),"");
  assert.ok(await page.isHidden("#trackingView"));
  for(const invalid of [valid.filter((_,i)=>i!==4),[...valid,valid[5]],
    [...valid,"2020-02-31,value,900"],[...valid,"2020-01-06,deposit,1450"],[valid[0]],
    [...valid,"2020-01-01,fee,1"],[...valid,"2020-01-06,buy,-1"],[...valid,"2020-01-06,other,1"]]){
   await load(invalid);
   assert.ok(await page.isHidden("#trackingView"));
   assert.equal(await page.locator("#trackingRows tr").count(),0);
  }
  await load([valid[0],"2020-01-03,deposit,100","2020-01-03,value,1100"]);
  assert.match(await page.textContent("#trackingSummary"),/return 0\.00%.*unknown/);
  await load(["2024-01-01,value,100","2024-02-01,deposit,40","2024-02-01,value,150"]);
  assert.match(await page.textContent("#trackingSummary"),/return 10.00%/);
  assert.deepEqual(requests,[]);
  console.log("Local account flow checks passed");
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
