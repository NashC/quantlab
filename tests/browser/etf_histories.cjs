"use strict";
const {chromium}=require("playwright"),assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path");
(async()=>{
 const browser=await chromium.launch({channel:"chrome"});
 try{
  const p=await browser.newPage({viewport:{width:390,height:844}});
  const requests=[];
  await p.route("**/*",r=>r.fulfill({contentType:"text/html",body:"<section></section>"}));
  await p.goto("http://127.0.0.1:45856/");
  p.on("request",r=>requests.push(r.url()));
  await p.addScriptTag({path:"src/quantlab/etf_histories.js"});
  await p.evaluate(()=>mountHistories(document.querySelector("section"),data=>window.picked=data));
  p.setDefaultTimeout(7000);
  const bad=async()=>{
   await p.setInputFiles("#historyFiles",{name:"LEADERBOARD.csv",mimeType:"text/csv",buffer:Buffer.from("edited")});
   await p.waitForFunction(()=>document.querySelector("#historyStatus").textContent.includes("Changed"));
   assert.equal(await p.evaluate(()=>window.picked),null);
   assert.ok(await p.isHidden("#historyView"));
  };
  await bad();
  if(process.argv[2]){
   const folder=process.argv[2];
   const files=fs.readdirSync(folder).filter(n=>n==="LEADERBOARD.csv"||n.endsWith("_paths.csv")).map(n=>path.join(folder,n));
   await p.setInputFiles("#historyFiles",files);
   await p.waitForFunction(()=>!document.querySelector("#historyStatus").textContent.startsWith("Checking"));
   console.log(await p.innerText("#historyStatus"));
   assert.equal(await p.locator("#historyPath option").count(),117);
   await p.selectOption("#historyPath","Equity|equal|5|strict");
   const result=await p.evaluate(()=>window.picked);
   assert.equal(result.fee_bp,5);
   assert.equal(result.includeEntry,true);
   await p.selectOption("#historyPath","20% BIL|efficiency|5|marked");
   assert.equal(await p.evaluate(()=>window.picked.includeEntry),false);
   assert.equal(result.days.length,2517);
   assert.equal(result.days.at(-1),"2020-12-31");
   assert.ok(Math.abs(result.wealth[0]-10000/1.0005)<1e-7);
   assert.ok(Math.abs(result.wealth.at(-1)-29322.212462519017)<1e-7);
   await p.click("#historyClear");
   assert.equal(await p.evaluate(()=>window.picked),null);
   await p.setInputFiles("#historyFiles",files.filter(n=>/classes_paths.csv|LEADERBOARD.csv/.test(n)));
   await p.waitForSelector("#historyView");
   await p.selectOption("#historyPath",{index:1});
   await bad();
  }
  assert.deepEqual(requests,[]);
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
