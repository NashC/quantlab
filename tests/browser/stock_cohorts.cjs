"use strict";
const {chromium}=require("playwright"),assert=require("node:assert/strict");
const {audit}=require("./run.cjs");
const path=require("node:path");
async function run(b,width,colorScheme){
  const p=await b.newPage({viewport:{width,height:900},colorScheme,isMobile:width<600});
  p.setDefaultTimeout(5000);
  const errors=[];
  p.on("pageerror",e=>errors.push(e.message));
  const effective="2024-06-24", a={ending_cash:9999,drawdown:-.01,buy_fee:5,sell_fee:4,net_return:-.0001};
  await p.route("**/*",async route=>{
    const req=route.request(), url=new URL(req.url()).pathname;
    if(url!=="/api/stock-cohorts"){
      const file={"/stock-cohorts":"stock_cohorts.html","/stock_cohorts.js":"stock_cohorts.js"}[url];
      return file?route.fulfill({path:path.resolve(__dirname,"../../src/quantlab/"+file)}):route.abort();
    }
    assert.equal(req.headers()["x-quantlab-token"],"__SESSION_TOKEN__");
    const data=req.postDataJSON();
    if(data.action==="inventory")return route.fulfill({json:{events:[{kind:"off_cycle",symbol:"XYZ",added:true,effective:"2025-07-23",announced:"2025-07-18"}],rows:[
      {effective,symbols:["KKR","GDDY","CRWD"],reasons:[],state:"COMPLETE"},
      {effective:"2025-06-23",symbols:[],reasons:["<b>Unknown</b>"],state:"BLOCKED"}]}});
    if(data.strategy?.interval){
      assert.deepEqual(data.strategy,{interval:5});
      return route.fulfill({json:{receipt:"d".repeat(64),result:{days:["D","B","S"],interval:5,
        additions:{...a,reset_fees:3,fills:[{},{execution:"2024-07-02"},{}]},buy_hold:a,
        benchmark:a,difference:0,sensitivity:true}}});
    }
    if(data.strategy){
      assert.deepEqual(data.strategy,{leader:5});
      assert.equal(data.holding,15);
      return route.fulfill({json:{receipt:"b".repeat(64),result:{days:["D","B","S"],additions:a,
        equal_weight:a,allocation:{KKR:1,GDDY:0,CRWD:0},benchmark:a,difference:0,sensitivity:true}}});
    }
    assert.deepEqual(data,{action:"run",effective,holding:20,cost:5});
    return route.fulfill({json:{receipt:"a".repeat(64),result:{days:[effective,"2024-06-25","2024-07-24"],
      additions:a,benchmark:a,difference:0,sensitivity:false}}});
  });
  await p.goto("http://127.0.0.1:43617/stock-cohorts");
  await p.click("#load");
  await p.waitForSelector("#calendar");
  assert.equal(await p.locator("#date option").count(),1);
  assert.match(await p.innerText("#rows"),/<b>Unknown/);
  await p.click("summary");
  assert.match(await p.innerText("#events"),/XYZ/);
  await p.click("#run");
  await p.waitForSelector("#result");
  assert.match(await p.innerText("#title"),/Prior pilot/);
  assert.match(await p.innerText("tbody"),/9,999/);
  await audit(p);
  await p.selectOption("#interval","5");
  await p.click("#run");
  await p.waitForSelector("#result");
  assert.match(await p.innerText("#resets"),/2024-07-02/);
  await p.selectOption("#allocation","custom");
  assert.equal(await p.locator("#weights input").count(),3);
  await p.locator("#weights input").first().fill("90");
  await p.click("#run");
  assert.match(await p.innerText("#status"),/total 100/);
  await audit(p);
  await p.selectOption("#allocation","leader");
  await p.click("#run");
  await p.waitForSelector("#result");
  assert.match(await p.innerText("#baseline"),/KKR 100/);
  await audit(p);
  await p.fill("#holding","7");
  assert.ok(await p.isHidden("#result"));
  assert.deepEqual(errors,[]);
  await p.close();
}
(async()=>{
  const b=await chromium.launch({channel:"chrome"});
  try{for(const w of [1360,390,320])for(const theme of ["light","dark"])await run(b,w,theme);}
  finally{await b.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
