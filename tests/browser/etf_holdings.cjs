"use strict";
const {chromium}=require("playwright"),assert=require("node:assert/strict");
(async()=>{
 const browser=await chromium.launch({channel:"chrome"});
 try{
  const p=await browser.newPage({viewport:{width:390,height:844}});
  const requests=[];
  p.on("request",r=>requests.push(r.url()));
  await p.setContent('<section id="container"></section>');
  await p.addScriptTag({path:"src/quantlab/etf_holdings.js"});
  await p.evaluate(()=>mountHoldings(document.querySelector("#container"),x=>window.snapshot=x));
  const read=()=>p.evaluate(()=>window.snapshot);
  const load=async(rows)=>{
    const csv='\ufeffas_of,symbol,market_value\r\n'+rows;
    await p.setInputFiles("#holdingsFile",{name:"fixture.csv",mimeType:"text/csv",buffer:Buffer.from(csv)});
    await p.waitForFunction(()=>document.querySelector("#holdingsStatus").textContent!=="Reading snapshot…");
  };
  const valid='2020-02-29,"spy",6000\r\n2020-02-29,TLT,2000\r\n2020-02-29,CASH,2000';
  await load(valid);
  assert.deepEqual(await read(),{as_of:"2020-02-29",weights:{SPY:.6,TLT:.2,CASH:.2}});
  assert.match(await p.innerText("#holdingsSummary"),/Cash 20.00%.*SPY 75.00%.*Effective holdings 1.60/);
  assert.doesNotMatch(await p.innerText("body"),/6000/);
  for(const bad of ["2021-02-29,SPY,1","2020-02-29,SPY,-5","2020-02-29,SPY,0","2020-02-29,SPY,1e6",
      "2020-02-29,<script>,5",valid+"\n2020-02-29,SPY,2",valid+"\n2020-03-01,QQQ,3"]){
   await load(bad);
   assert.equal(await read(),null);
   assert.equal(await p.locator("#holdingsRows tr").count(),0);
  }
  await load("2020-01-01,CASH,50");
  assert.match(await p.innerText("#holdingsSummary"),/No invested positions/);
  await p.click("#holdingsClear");
  assert.equal(await read(),null);
  assert.deepEqual(requests,[]);
  console.log("Holdings import and diagnostics passed offline.");
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
