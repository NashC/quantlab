"use strict";
const {chromium}=require("playwright");
const fs=require("node:fs"),path=require("node:path"),assert=require("node:assert/strict");
const {audit}=require("./run.cjs");
const base="http://127.0.0.1:43233";
async function run(b,width,colorScheme){
 const p=await b.newPage({viewport:{width,height:900},colorScheme,isMobile:width<600});
 p.setDefaultTimeout(5000);
 const errors=[];
 p.on("pageerror",e=>errors.push(e.message));
 const id="a".repeat(64);
 let spec;
 await p.route("**/*",r=>{
   const url=new URL(r.request().url()).pathname;
   if(!url.startsWith("/api/")){
     const file={"/rotation":"rotation.html","/rotation.js":"rotation.js","/studio.css":"explore_studio.css"}[url];
     if(!file)return r.abort();
     return r.fulfill({path:path.resolve(__dirname,"../../src/quantlab/"+file)});
   }
   const v=r.request().postDataJSON();
   const send=json=>r.fulfill({json});
   if(v.action==="preview"){
     spec=v.spec;
     assert.equal(spec.top_n,3);
     assert.equal(v.axes.allocation.length,4);
     assert.equal(v.spec.target_pct,8);
     assert.equal(v.axes.defense.length,3);
     return send({state:"READY",variants:[spec],check:id,source:id});
   }
   if(v.action.startsWith("job-")){
     if(v.action!=="job-status")assert.equal(v.grid,id);
     if(v.action==="job-pause")assert.equal(v.run,"current");
     return send({grid:id,run:"current",total:3,reviewed:1,failed:0,state:v.action==="job-start"?"RUNNING":"PAUSED"});
   }
   if(["benchmark","joint","history","horizons"].includes(v.action)){
     assert.equal(v.sha256,id);
     if(v.action==="benchmark")assert.deepEqual(v.weights,{AGG:4025,SPY:5975,GLD:0,BIL:0});
     return send({sha256:id,html:"<h1>"+v.action+"</h1>"});
   }
   if(v.action==="robustness"){
     assert.equal(v.sha256,id);
     return send({sha256:id,html:"<h1>Fees and delays</h1>"});
   }
   if(["windows","family"].includes(v.action)){
     assert.equal(v.grid,id);
     return send({state:"REVIEW",grid:id,report_sha256:id,html:"<h2>"+v.action+"</h2>"});
   }
   if(v.action==="walk"){
     assert.equal(v.grid,id);
     return send({state:"HISTORICAL",sha256:id,html:"<h1>Annual selections</h1>"});
   }
   if(v.action==="freeze")return send({grid:id});
   if(v.action==="step"){
     const m={cagr:"0.05",max_drawdown:"0.1",cost_usd:"5"};
     return send({index:v.index,total:3,spec,path_id:id,sha256:id,state:v.index===1?"FAILED":"COMPLETE",
       reason:"Zero variance",metrics:{strategy:m,monthly:m,benchmark:m}});
   }
   if(v.action==="replay")return send({state:"REPLAY_VERIFIED",portfolio_analysis:true,sha256:id,html:"<p>verified</p>",message:"ok"});
   assert.equal(v.action,"analyze");
   return send({entry:"2017-01-03",symbols:spec.symbols,html:"<h1>Attribution</h1>",stress:"<h1>Stress</h1>",
    holdings:{as_of:"2025-12-31",weights:{AGG:"0.25",SPY:"0.5",GLD:"0.25",BIL:"0"},
      shocks_pct:{"Equity crash":{AGG:-10,GLD:5,SPY:-35,BIL:0}}},
    frontier:{points:[{weights:{AGG:1,SPY:0,GLD:0,BIL:0},volatility:.1,expected_return:-.02},
      {weights:{AGG:.25,SPY:.5,GLD:.25,BIL:0},volatility:.2,expected_return:.06}]}});
 });
 await p.goto(base+"/rotation#funds=AGG,GLD,SPY");
 await p.selectOption("#selection","all");
 await p.selectOption("#defense","volatility");
 await p.fill("#target_pct","8");
 await p.check("#varyDefense");
 assert.ok(await p.isDisabled("#top_n"));
 await p.click("#preview");
 await p.waitForSelector("#freeze:enabled");
 await p.fill("#fee_bp","9");
 assert.ok(await p.isDisabled("#freeze"));
 await p.click("#preview");
 await p.click("#freeze");
 await p.getByText(/Finished.*1 failed/).waitFor();
 assert.equal(await p.locator("#cases article").count(),3);
 assert.match(await p.innerText("#cases"),/Same daily wealth as trial 1/);
 await p.click("#preview");
 await p.waitForSelector("#freeze:enabled");
 await p.click("#resume");
 await p.getByText(/Finished.*1 failed/).waitFor();
 assert.ok(await p.isDisabled("#freeze"));
 await p.locator("#cases button").first().click();
 await p.click("#analyze");
 await p.frameLocator("#stress").locator("h1").waitFor();
 await p.waitForSelector("#points td");
 await p.locator("#frontier svg").scrollIntoViewIfNeeded();
 assert.match(await p.innerText("#frontier p"),/75.00%.*150.00%/);
 assert.equal(await p.locator("#frontier tr").nth(2).locator("td").last().innerText(),"-8.00");
 await p.locator("#frontier circle").last().click();
 assert.match(await p.innerText("#frontier p"),/ 0.00%/);
 await p.locator("#frontier select").last().selectOption("0");
 assert.equal(await p.locator("#frontier tr").nth(2).locator("td").last().innerText(),"8.00");
 await audit(p);
 const requests=[];
 const watch=req=>requests.push(req.url());
 p.on("request",watch);
 assert.match(await p.innerText("#drift"),/2025-12-31/);
 await p.getByLabel("AGG (USD)").fill("75.00");
 const shock=p.locator("#drift table").last().locator("td");
 assert.deepEqual(await shock.allTextContents(),["-$7.50","-10.00%","-18.75%","8.75"]);
 await p.getByLabel("Other (USD)").fill("25");
 assert.match(await p.innerText("#drift"),/Other is uncovered .*25.00%/);
 assert.deepEqual(await shock.allTextContents(),["-$7.50","—","-18.75%","—"]);
 assert.match(await p.innerText("#drift"),/drift · 75.00%/);
 assert.equal(await p.locator("#drift tr").nth(1).locator("td").last().innerText(),"50.00");
 await audit(p);
 await p.getByLabel("AGG (USD)").fill("");
 assert.match(await p.innerText("#drift"),/Shock coverage · 0.00%/);
 assert.deepEqual(await shock.allTextContents(),["—","—","-18.75%","—"]);
 for(const bad of ["-1","1e3","0.001","1,000"]){
   await p.getByLabel("AGG (USD)").fill(bad);
   assert.equal(await p.locator("#drift table").count(),0);
 }
 await p.getByLabel("AGG (USD)").fill("0.09");
 assert.match(await p.innerText("#drift"),/\$25\.09 entered/);
 await p.getByText("Clear holdings").click();
 assert.equal(await p.getByLabel("Other (USD)").inputValue(),"");
 assert.deepEqual(requests,[]);
 p.off("request",watch);
 await p.click("#robust");
 await p.frameLocator("#robustReport").locator("h1").waitFor();
 await p.click("#custom summary");
 await p.getByLabel("AGG (%)",{exact:true}).fill("40.25");
 await p.locator("#benchmark").press("Enter");
 assert.match(await p.innerText("#robustStatus"),/total 100/);
 await p.getByLabel("SPY (%)",{exact:true}).fill("59.75");
 for(const action of ["benchmark","history","joint","horizons"]){
   await p.locator("#"+action).press("Enter");
   await p.locator("#robustReport").waitFor({state:"visible"});
   await p.locator("#robustReport").scrollIntoViewIfNeeded();
   await p.frameLocator("#robustReport").locator("h1").filter({hasText:action}).waitFor();
 }
 await audit(p);
 await p.locator("#background").press("Enter");
 await p.waitForSelector("#stopJob:enabled");
 await p.click("#stopJob");
 await p.getByText(/PAUSED.*1 of 3/).waitFor();
 await p.click("#monitor");
 for(const action of ["windows","family"]){
   await p.locator("#"+action).press("Enter");
   await p.frameLocator("#walk-report").getByText(action,{exact:true}).waitFor();
 }
 await p.locator("#walk").press("Enter");
 await p.frameLocator("#walk-report").locator("h1").waitFor();
 await audit(p);
 await p.fill("#grid","bad");
 assert.ok(await p.isHidden("#walk-report"));
 await p.fill("#digest","invalid");
 assert.equal(await p.locator("#drift input").count(),0);
 assert.deepEqual(errors,[]);
 await p.close();
 console.log("Passed portfolio studio",width,colorScheme);
}
(async()=>{
 const b=await chromium.launch({channel:"chrome"});
 try{for(const width of [1360,390,320])for(const theme of ["light","dark"])await run(b,width,theme);}
 finally{await b.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
