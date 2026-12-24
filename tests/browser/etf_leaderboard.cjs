"use strict";
const {chromium}=require("playwright"), assert=require("node:assert/strict");
const path=require("node:path");
(async()=>{
 const browser=await chromium.launch({channel:"chrome"});
 try {
  const p=await browser.newPage({viewport:{width:390,height:844}});
  const requests=[];
  p.on("request",r=>requests.push(r.url()));
  p.setDefaultTimeout(4000);
  await p.setContent('<section></section>');
  await p.addScriptTag({path:path.resolve(__dirname,"../../src/quantlab/etf_leaderboard.js")});
  await p.evaluate(()=>mountLeaderboard(document.querySelector("section")));
  const headers="case,menu,model,name,benchmark,fee_bp,cagr,benchmark_cagr,drawdown,benchmark_loss,volatility,turnover,gaps,peer_gaps,start,end";
  const sample='loss,Stocks,one,"A ""quoted"" name","Peer, basket",5,.2,.1,.3,.4,.2,1,4,1,2015-01-02,2020-12-31';
  async function load(...rows){
   await p.setInputFiles("#leaderFile",{name:"test.csv",mimeType:"text/csv",buffer:Buffer.from([headers,...rows].join("\r\n"))});
   await p.waitForFunction(()=>document.querySelector("#leaderStatus").textContent);
  }
  await load(sample,sample.replace(",5,",",15,"),sample.replace("loss","marked"));
  assert.equal(await p.locator("#leaderGroup option").count(),3);
  assert.equal(await p.locator("#leaderRows tr").count(),1);
  assert.deepEqual((await p.locator("#leaderRows td").allTextContents()).slice(0,7),
   ['A "quoted" name','Peer, basket','20.00%','10.00%','10.00 pp','4','1']);
  assert.ok(await p.isVisible("#leaderWarning"));
  for(const bad of [sample.replace("2020","2021"),sample.replace(".2","NaN"),sample+'"',sample.replace(",4,1,",",-2,1,")]){
   await load(bad);
   assert.ok(await p.isHidden("#leaderView"));
   assert.equal(await p.locator("#leaderRows tr").count(),0);
  }
  await load(sample,sample);
  assert.match(await p.innerText("#leaderStatus"),/Repeated/);
  await p.setInputFiles("#leaderFile",{name:"bad.csv",mimeType:"text/csv",buffer:Buffer.from(headers+",excess\n"+sample+",0.25")});
  await p.waitForFunction(()=>document.querySelector("#leaderStatus").textContent.includes("excess"));
  assert.ok(await p.isHidden("#leaderView"));
  if(process.argv[2]){
   await p.setInputFiles("#leaderFile",process.argv[2]);
   await p.waitForSelector("#leaderView");
   const count=await p.locator("#leaderGroup option").count();
   let rows=0;
   for(let index=0;index<count;index++){
    await p.selectOption("#leaderGroup",{index});
    rows+=await p.locator("#leaderRows tr").count();
   }
   assert.equal(await p.innerText("#leaderStatus"),rows+" imported comparisons · "+count+" matched groups");
   console.log(rows,count);
  }
  assert.deepEqual(requests,[]);
 } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
