"use strict";
const {chromium} = require("playwright");
const fs = require("node:fs");
const path = require("node:path");
const assert = require("node:assert/strict");
const {audit} = require("./run.cjs");
const root = path.resolve(__dirname,"../../src/quantlab");
const source = name => fs.readFileSync(path.join(root,name),"utf8");
const base = "http://127.0.0.1:43217";
const a = {scope:"d".repeat(64),cap_pct:70,result_id:"a".repeat(64),family:"single",label:"Momentum <safe>",symbols:["SPY"],
  start:"2017-01-03",through:"2025-12-31",fee_bp:5,lookback:252,frequency:"monthly",allocation:"equal",
  cagr:"0.08",max_drawdown:"0.17",turnover:"1.56",control_cagr:"0.09",control_drawdown:"0.11",hold_cagr:"0.12",hold_drawdown:"0.22",saved_utc:"2026-12-21T01:02:03Z"};
const rows = [a,{...a,result_id:"b".repeat(64),label:"Alternate",cagr:"0.1",allocation:"inverse_volatility"},
  {...a,result_id:"c".repeat(64),family:"batch",label:"Other",frequency:"quarterly"}];
async function test(browser,width,colorScheme) {
  const p = await browser.newPage({viewport:{width,height:900},colorScheme,isMobile:width<600});
  p.setDefaultTimeout(5000);
  let mismatch=false;
  const errors = [];
  p.on("pageerror",e=>errors.push(e.message));
  await p.route("**/*",r=>{
    const req=r.request(), url=req.url();
    if(url===base+"/experiments")return r.fulfill({contentType:"text/html",body:source("experiment_library.html").replace("__SESSION_TOKEN__","fixture")});
    if(url===base+"/studio.css") return r.fulfill({contentType:"text/css",body:source("explore_studio.css")});
    if(url===base+"/experiment_library.js") return r.fulfill({contentType:"text/javascript",body:source("experiment_library.js")});
    assert.equal(req.headers()["x-quantlab-token"],"fixture");
    if(url===base+"/api/experiments") return r.fulfill({json:{rows,skipped:1}});
    assert.equal(url,base+"/api/strategy");
    assert.deepEqual(req.postDataJSON(),{action:"replay",sha256:rows[2].result_id});
    return r.fulfill({json:{state:"REPLAY_VERIFIED",sha256:mismatch?a.result_id:rows[2].result_id,html:"<h1>Replay</h1>"}});
  });
  await p.goto(base+"/experiments");
  await p.getByRole("heading",{name:"Momentum <safe>"}).waitFor();
  assert.equal(await p.locator("#scope option").count(),2);
  assert.equal(await p.locator("#plot circle").count(),3);
  assert.equal(await p.locator("#plot rect").count(),2);
  await p.selectOption("#case","1");
  assert.match(await p.innerText("#inspect"),/10.00% CAGR/);
  await p.click("#inspect-card");
  assert.ok(await p.locator("#case-1:focus").count());
  assert.match(await p.locator("#scope option").last().innerText(), /quarterly/);
  await p.selectOption("#scope","1");
  assert.equal(await p.locator("#case option").count(),1);
  assert.match(await p.innerText("#inspect"),/Other/);
  await p.fill("#query","no-such-symbol");
  assert.ok(await p.isHidden("#risk"));
  await p.fill("#query","");
  assert.equal(await p.locator("safe").count(),0);
  await audit(p);
  await p.selectOption("#family","single");
  assert.equal(await p.locator("#results section").count(),2);
  await p.getByText("Compare",{exact:true}).first().click();
  await p.selectOption("#allocation","inverse_volatility");
  await p.getByText("Compare",{exact:true}).click();
  assert.match(await p.innerText("#hint"),/-2.00/);
  await audit(p);
  await p.getByText("Remove",{exact:true}).click();
  await p.fill("#query","");
  await p.selectOption("#allocation","");
  await p.selectOption("#family","batch");
  await p.getByText("Compare",{exact:true}).click();
  assert.match(await p.innerText("#hint"),/withheld/);
  await p.click("#clear");
  await p.getByText("Replay batch").click();
  await p.frameLocator("iframe").locator("h1").waitFor();
  assert.equal(await p.locator("iframe").getAttribute("sandbox"),"");
  mismatch=true;
  await p.click("#close");
  await p.getByText("Replay batch").click();
  await p.getByText(/Replay failed/).waitFor();
  assert.ok(await p.isHidden("iframe"));
  assert.deepEqual(errors,[]);
  await p.close();
  console.log("Passed experiment library",width,colorScheme);
}
(async()=>{
  const browser=await chromium.launch({channel:"chrome",headless:true,args:["--disable-background-networking"]});
  try {
    for (const width of [1360,390,320]) for (const scheme of ["light","dark"]) await test(browser,width,scheme);
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
