const {chromium}=require("playwright"),assert=require("node:assert/strict"),fs=require("node:fs");
(async()=>{
 const browser=await chromium.launch({channel:"chrome"});
 try{
  for(const width of [1280,390]){
   const p=await browser.newPage({viewport:{width,height:880}});
   const errors=[];p.on("pageerror",e=>errors.push(String(e)));p.setDefaultTimeout(6000);
   const start=Date.now();
   const target=process.argv[2];
   const url=target.startsWith("http://127.0.0.1:")?target:require("node:url").pathToFileURL(target).href;
   await p.goto(url+"#etf");
   const answer=p.locator("#answer");
   await answer.getByText(/strict dated universe/).waitFor();
   assert.match(await p.locator("#funnel").innerText(),/586 of 3280 fixed comparisons available/);
   const cold=Date.now()-start;
   for(const [id,n,scope] of [["etfQualified",227,"qualified_holding"],["etfSensitivity",54,"sensitivity_only"]]){
    const panel=p.locator("#"+id);
    await panel.locator("summary").click();
    assert.equal(await panel.locator("tr").count(),n+1,await panel.innerText().then(x=>x.slice(0,260)));
    const [csv]=await Promise.all([p.waitForEvent("download"),panel.locator("button").click()]);
    const rows=fs.readFileSync(await csv.path(),"utf8").trim().split(/\r?\n/).slice(1);
    assert.equal(rows.length,n);
    assert(rows.every(x=>x.endsWith(","+scope)));
    if(width===1280&&process.env.QL_REPLAYS)await csv.saveAs(require("path").join(process.env.QL_REPLAYS,csv.suggestedFilename()));
    await panel.locator("summary").click();
   }
   assert.equal(await p.locator("#mode option").count(),1);
   assert.match(await p.locator("#funnel").innerText(),/359 \/ 3280/);
   await p.locator("#funnel summary").click();
   assert.equal(await p.locator("#funnel select:not(#gapSize) option").count(),120);
   await p.selectOption("#gapSize","1");
   const remaining=p.locator("#remainingRows");
   assert.match(await remaining.innerText(),/CURE.*48/);
   assert.match(await remaining.innerText(),/ASHR.*32/);
   await p.selectOption("#gapSize","2");
   assert.match(await remaining.innerText(),/ASHR.*CURE.*24/);
   assert.match(await remaining.innerText(),/EZJ.*95/);
   await p.selectOption("#funnel select:not(#gapSize)","0");
   assert.match(await p.locator("#funnel").innerText(),/2011-01-03/);
   assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   const ms=await p.evaluate(()=>{
    const form=document.querySelector("#form"),t=performance.now();
    for(let i=0;i<5;i++)form.requestSubmit();
    return (performance.now()-t)/5;
   });
   const [download]=await Promise.all([p.waitForEvent("download"),answer.getByText("Export comparison JSON").click()]);
   const bytes=fs.readFileSync(await download.path());
   if(process.env.QL_ETF_TEST&&width===1280)await download.saveAs(process.env.QL_ETF_TEST);
   console.log(width,cold,ms,JSON.parse(bytes).settings);
   await answer.getByText("Save in this browser").click();
   await answer.getByText("Saved in this browser").waitFor();
   await p.locator("#years .hold").first().click();
   assert.match(await answer.innerText(),/Comparison blocked/);
   await p.reload();
   await p.getByText("Saved comparisons",{exact:true}).click();
   await p.locator("#savedRuns button").first().click();
   await answer.getByText(/Saved run verified/).waitFor();
   await p.getByRole("button",{name:"US stocks"}).click();
   await p.locator("#qualifiedRuns summary").waitFor();
   await p.locator("#reopen").setInputFiles({name:"etf.json",mimeType:"application/json",buffer:bytes});
   await answer.getByText(/Replay rejected/).waitFor();
   await p.getByRole("button",{name:"US ETFs"}).click();
   await p.locator(".fundView #answer").waitFor();
   await p.locator("#reopen").setInputFiles({name:"etf.json",mimeType:"application/json",buffer:bytes});
   await answer.getByText(/Replay matched/).waitFor();
   const fixed=await p.locator("#funnel").innerText();
   await p.selectOption("#fund","QQQ");
   await p.selectOption("#metric","momentum_126");
   await p.locator("#form").evaluate(form=>form.requestSubmit());
   assert.match(await answer.innerText(),/QQQ/);
   assert.equal(await p.locator("#funnel").innerText(),fixed);
   assert.match(await p.locator("#coverageGaps summary").innerText(),/Fixed reference.*SPY/);
   assert.match(await p.locator("#funnel").innerText(),/Fixed SPY runs/);
   assert.deepEqual(errors,[]);await p.close();
  }
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
