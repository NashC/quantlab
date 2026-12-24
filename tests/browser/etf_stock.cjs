"use strict";
const {chromium}=require("playwright"),assert=require("node:assert/strict");
const {join}=require("node:path");
(async()=>{
 const b=await chromium.launch({channel:"chrome"});
 try{
  const p=await b.newPage({viewport:{width:390,height:844}});
  p.setDefaultTimeout(6000);
  const errors=[],requests=[];
  p.on("pageerror",e=>errors.push(e.message));
  await p.goto(process.argv[2]);
  await p.click("#stockStudiesPanel summary");
  p.on("request",r=>requests.push(r.url()));
  const files=["RANK_STRESS","PAYMENT_DELAYS","RANK_GAPS","RANK_EVENTS"].map(s=>join(process.argv[3],"STOCK_"+s+".csv"));
  await p.setInputFiles("#stockFiles",files);
  await p.waitForSelector("#stock_rank");
  const rows=k=>p.locator("#stock_"+k+" tbody tr");
  for(const [k,n] of Object.entries({rank:4,delay:20,gaps:443,events:27}))assert.equal(await rows(k).count(),n);
  for(const t of ["0.0","0.5","0.9","1.0"])for(const o of ["0.0","1.0"]){
   await p.selectOption("#stock_rank_terminal",t);await p.selectOption("#stock_rank_other",o);
   assert.match(await rows("rank").first().innerText(),/efficiency/);
   assert.match(await rows("rank").nth(1).innerText(),/momentum/);
  }
  await p.selectOption("#stock_delay_model","momentum");
  assert.equal(await rows("delay").count(),5);
  assert.match(await rows("delay").nth(1).innerText(),/-3.27/);
  await p.selectOption("#stock_delay_lag","2");
  assert.equal(await rows("delay").count(),1);
  await p.fill("#stock_events input","nti");
  assert.equal(await rows("events").count(),1);
  assert.equal(await rows("events").first().locator("td").nth(5).innerText(),"—");
  await p.fill("#stock_events input","");
  await p.fill("#stock_gaps input","no-such-symbol");
  assert.equal(await rows("gaps").count(),0);
  await p.fill("#stock_gaps input","");
  await p.selectOption("#stock_gaps_cause","absent");
  assert.equal(await rows("gaps").count(),41);
  assert.match(await rows("gaps").first().innerText(),/SUG/);
  await p.selectOption("#stock_events_status","estimated");
  assert.equal(await rows("events").count(),73);
  const marks=["QUEUE","STRESS","REVIEW"].map(s=>join(process.argv[3],"STOCK_MARK_"+s+".csv"));
  await p.setInputFiles("#stockFiles",[marks[0]]);
  await p.waitForSelector("#stock_queue");
  assert.match(await rows("queue").first().innerText(),/Unknown/);
  await p.setInputFiles("#stockFiles",files.concat(marks));
  await p.waitForSelector("#stock_marks");
  assert.equal(await rows("queue").count(),242);
  assert.equal(await rows("marks").count(),443);
  await p.selectOption("#stock_queue_state","New date");
  assert.equal(await rows("queue").count(),27);
  await p.selectOption("#stock_marks_group","Provisional only");
  assert.equal(await rows("marks").count(),100);
  await p.fill("#stock_marks input","CEMI");
  assert.match(await rows("marks").first().innerText(),/-60.83%.*None/);
  assert.match(await p.innerText("#stock_orders .callout"),/503 → 279.*332/);
  await p.selectOption("#stock_orders_case","extremes");
  assert.match(await p.innerText("#stock_orders .callout"),/503 → 162.*341/);
  assert.match(await rows("stress").nth(1).innerText(),/14.01%.*13.30%/);
  for(const t of ["0.0","0.5","0.9","1.0"])for(const o of ["0.0","1.0"]){
   await p.selectOption("#stock_stress_terminal",t);
   await p.selectOption("#stock_stress_other",o);
   assert.equal(await rows("stress").count(),4);
   assert.match(await p.innerText("#stock_stress .callout"),/0 models changed rank/);
  }
  await p.setInputFiles("#stockFiles",[files[0],files[0]]);
  await p.waitForFunction(()=>document.getElementById("stockStatus").textContent.includes("Duplicate"));
  assert.equal(await rows("rank").count(),0);
  await p.setInputFiles("#stockFiles",{name:"test.csv",mimeType:"text/csv",buffer:Buffer.from("wrong")});
  await p.waitForFunction(()=>document.getElementById("stockStatus").textContent.includes("unrecognized"));
  await p.setInputFiles("#stockFiles",files);
  await p.click("#stockClear");
  assert.equal(await rows("events").count(),0);
  assert.deepEqual(errors,[]);assert.deepEqual(requests,[]);
  console.log("All seven Worker 3 reports passed mobile Chrome with no requests during import.");
 }finally{await b.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
