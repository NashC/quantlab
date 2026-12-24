"use strict";
const {chromium}=require("playwright"),assert=require("node:assert/strict"),fs=require("node:fs");
(async()=>{
 const browser=await chromium.launch({channel:"chrome"});
 try{
  const p=await browser.newPage({viewport:{width:390,height:844}});
  p.setDefaultTimeout(6000);
  const errors=[],requests=[];
  p.on("pageerror",e=>errors.push(e.message));
  await p.goto(process.argv[2]);
  await p.click("#menuPanel summary");
  p.on("request",r=>requests.push(r.url()));
  const path=process.argv[3]+"/ETF_COMPARISON.csv";
  const [header,...lines]=fs.readFileSync(path,"utf8").trim().split(/\r?\n/);
  const data=lines.map(line=>Object.fromEntries(header.split(",").map((key,i)=>[key,line.split(",")[i]])));
  await p.setInputFiles("#menuFile",path);
  await p.waitForSelector("#menuView");
  const select=(id,v)=>p.selectOption("#menu"+id,v);
  const contents=()=>p.locator("#menuRows tr").evaluateAll(rs=>rs.map(r=>Array.from(r.cells,c=>c.textContent)));
  const menus=await p.locator("#menuUniverse option").evaluateAll(os=>os.map(o=>o.value));
  assert.equal(menus.length,5);
  let blocked=0,seen=0;
  for(const menu of menus){
   await select("Universe",menu);
   for(const f of ["5","15"])for(const v of ["strict","marked","loss"]){
    await select("Fee",f);await select("Value",v);
    const group=data.filter(r=>[r.menu,r.start,r.end].join("|")===menu&&r.fee_bp===f&&r.valuation===v);
    const display=await contents();
    assert.equal(display.length,14);
    const spy=group.find(r=>r.model==="SPY");
    const equal=group.find(r=>r.model==="equal");
    const keys=await p.locator("#menuModel option").evaluateAll(os=>os.map(o=>o.value));
    for(const [index,row] of display.entries()){
     const actual=group.find(r=>r.model===keys[index]);
     assert.equal(row[7],actual.reason||"Available");
     if(!actual.reason){
      assert.equal(row[1],(100*actual.cagr).toFixed(2)+"%");
      assert.equal(row[2],((actual.cagr-spy.cagr)*100).toFixed(2)+" pp");
     }
     if(keys[index]==="mix_risk")assert.equal(row[8],"SPY at combined risk");
     seen++;
     if(row[7]!=="Available"){
      blocked++;assert.ok(group.some(r=>r.reason===row[7]));
      assert.ok(row.slice(1,7).every(v=>v==="—"));
     }
     if(equal.reason)assert.equal(row[3],"—");
    }
   }
  }
  assert.equal(seen,420);assert.equal(blocked,58);
  await select("Universe",menus.find(x=>x.startsWith("broad|")));
  await select("Fee","5");await select("Value","strict");
  await select("Question","valuation");
  assert.deepEqual((await contents())[1].slice(1,4),["—","6.88%","6.68%"]);
  assert.equal((await contents())[1][7],"15");
  await select("Question","fees");
  assert.deepEqual((await contents())[1].slice(1,4),["—","—","—"]);
  await select("Value","marked");
  assert.equal((await contents())[5][2],"9.46%");
  await select("Question","years");await select("Model","momentum");await select("Value","strict");
  assert.equal((await contents()).length,10);
  assert.ok((await contents()).every(r=>r[1]==="—"&&r[4]==="—"));
  await select("Universe",menus.find(x=>x.startsWith("earlier|")));
  assert.equal((await contents())[0][0],"2001");
  await select("Model","SPY");
  assert.match(await p.innerText("#menuNote"),/10 tied.*Equal weight/);
  assert.ok(!JSON.stringify(await contents()).includes("NaN"));
  await p.setInputFiles("#menuFile",{name:"bad.csv",mimeType:"text/csv",buffer:Buffer.from("bad")});
  await p.waitForFunction(()=>document.querySelector("#menuStatus").textContent.includes("unchanged"));
  assert.equal((await contents()).length,0);
  await p.setInputFiles("#menuFile",path);await p.click("#menuClear");
  assert.ok(await p.isHidden("#menuView"));assert.deepEqual(errors,[]);assert.deepEqual(requests,[]);
  console.log(seen,"results,",blocked,"blocked, four views passed offline.");
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
