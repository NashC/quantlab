const {chromium}=require('playwright'),assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({channel:'chrome'});
 try{
  for(const width of [1280,390]){
   const page=await browser.newPage({viewport:{width,height:900}});
   const errors=[];page.on("pageerror",e=>errors.push(String(e)));
   page.setDefaultTimeout(6000);
   await page.goto(require("node:url").pathToFileURL(process.argv[2]).href);
   const answer=page.locator('#answer'),run=()=>page.locator('#form button').click();
   assert.deepEqual(errors,[]);
   await page.locator("#qualifiedRuns summary").click();
   assert.match(await page.locator("#qualifiedRuns").innerText(),/25 verified comparisons/);
   assert.equal(await page.locator("#qualifiedRuns tr").count(),26);
   const [csv]=await Promise.all([page.waitForEvent("download"),page.getByText("Download all 25 comparisons").click()]);
   assert.equal(require("node:fs").readFileSync(await csv.path(),"utf8").trim().split("\n").length,26);
   if(process.env.QL_REPLAY_CSV&&width===1280)await csv.saveAs(process.env.QL_REPLAY_CSV);
   for(const [day,count] of [["2014-05-02",12],["2015-12-18",1],["2018-12-21",12]]){
    await page.selectOption("#qualifiedRuns select",day);
    assert.equal(await page.locator("#qualifiedRuns tr").count(),count+1);
   }
   await page.locator("#qualifiedRuns summary").click();
   assert.match(await answer.innerText(),/4 allocations/);
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   const [download]=await Promise.all([page.waitForEvent('download'),answer.getByText('Export comparison JSON').click()]);
   const result=JSON.parse(require('node:fs').readFileSync(await download.path(),'utf8'));
   assert.equal(result.strategy.log.length,4);
   assert.equal(result.control.log.length,1);
   console.log(width,result.strategy.nav,result.control.nav,result.strategy.fees);
   await answer.getByText("Worst drawdown and recovery").click();
   assert.match(await answer.innerText(),/2019-07-11.*2019-10-01.*Still underwater/);
   await answer.getByText("Trading cost sensitivity").click();
   await answer.getByText("49.60%",{exact:true}).waitFor();
   await page.locator("#tradeChecks > summary").click();
   assert.equal(await page.locator("#tradeChecks tr").count(),41);
   await answer.getByText("$153.86",{exact:true}).waitFor();
   await page.selectOption("#tradeChecks select:first-of-type","Needs review");
   assert.equal(await page.locator("#tradeChecks tr").count(),22);
   await page.selectOption("#tradeChecks select:first-of-type","exact amount");
   assert(await page.locator("#tradeChecks tr").count()<41);
   await page.selectOption("#followStatus","Ranked overlap");
   assert.equal(await page.locator("#followRows summary").count(),1);
   assert.match(await page.locator("#followRows").innerText(),/TSE/);
   await page.locator("#coverageGaps summary").click();
   await page.locator("#priceReview > summary").click();
   const prices=await page.locator("#priceReview").innerText();
   assert.match(prices,/37 affected rule windows/);
   assert.match(prices,/Awaiting raw closes/);
   assert.match(prices,/Large move corroborated/);
   assert.equal(prices.match(/adjustment explained/g).length,2);
   assert.match(await page.locator("#coverageGaps").innerText(),/NTRI/);
   assert.match(await page.locator("#coverageGaps").innerText(),/SPY\s+2\s+13/);
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   await answer.getByText("Save in this browser").click();
   await answer.getByText("Saved in this browser").waitFor();
   await page.evaluate(()=>localStorage.setItem("quantlab.saved.v1.000","{"));
   await page.reload();
   await page.getByText("Saved comparisons",{exact:true}).click();
   await page.fill("#findRun","QQQ");
   assert.equal(await page.locator("#savedRuns button").count(),0);
   await page.fill("#findRun","SPY");
   await page.fill("#count","4");
   await page.locator("#savedRuns button").first().click();
   await answer.getByText(/Saved run verified/).waitFor();
   assert.equal(await page.inputValue("#count"),"10");
   await answer.getByText("Show drawdowns").click();
   assert.match(await answer.innerText(),/Decline from running peak/);
   await page.fill("#count","5");await run();
   assert.match(await answer.innerText(),/Matched runs · 2 of 2/);
   await answer.getByText("Save in this browser").click();
   await answer.getByText("Saved in this browser").waitFor();
   const [bundle]=await Promise.all([page.waitForEvent("download"),page.getByText("Export saved comparisons").click()]);
   const multi=JSON.parse(require("node:fs").readFileSync(await bundle.path(),"utf8"));
   assert.equal(multi.runs.length,2);
   if(width===1280&&process.env.QL_TEST_BUNDLE)await bundle.saveAs(process.env.QL_TEST_BUNDLE);
   await page.fill("#cost","12");await run();
   assert.match(await answer.innerText(),/Matched runs · 1 of 3/);
   await page.reload();
   const reopen=async payload=>page.locator("#reopen").setInputFiles({
    name:"comparison.json",mimeType:"application/json",buffer:Buffer.from(JSON.stringify(payload))});
   for(const invalid of [{...result,batch:"wrong"},{...result,control:{...result.control,nav:1}},
     {...result,strategy:{...result.strategy,path:[0]}}]){
    await reopen(invalid);
    await answer.getByText(/Replay rejected/).waitFor();
    assert.match(await answer.innerText(),invalid.batch==="wrong"?/Snapshot/:/account values/);
    assert.equal(await answer.locator("canvas").count(),0);
   }
   await reopen({...multi,runs:[multi.runs[0],multi.runs[0]]});
   await answer.getByText(/Duplicate comparison/).waitFor();
   await reopen({...multi,runs:[multi.runs[0],{...multi.runs[1],batch:"bad"}]});
   await answer.getByText(/Replay rejected/).waitFor();
   assert.equal(await answer.locator("canvas").count(),0);
   await page.fill("#count","4");
   await reopen(Object.fromEntries(Object.entries(result).reverse()));
   await answer.getByText(/Replay matched/).waitFor();
   assert.equal(await page.inputValue("#count"),"10");
   assert.match(await answer.innerText(),/Matched runs · 1 of 1/);
   assert.equal(await page.locator('#years button').count(),10);
   await page.locator('#years button.hold').first().click();
   assert.match(await answer.innerText(),/Comparison blocked/);
   await page.getByRole('button',{name:'2019 ✓'}).click();
   assert.match(await answer.innerText(),/4 allocations/);
   await page.selectOption('#from','0');
   assert.equal(await answer.innerText(),'');
   await run();
   assert.match(await answer.innerText(),/Comparison blocked/);
   assert.equal(await page.locator('canvas').count(),0);
   const span=page.locator("#alternatives button").filter({hasText:/^Run /});
   await span.click();
   assert.match(await answer.innerText(),/Strategy return/);
   assert.equal(await page.inputValue("#mode"),"strict");
   await page.selectOption("#to","35");
   await page.selectOption('#from','39');await run();
   assert.match(await answer.innerText(),/Choose a last/);
   await page.selectOption('#from','32');
   for(const symbol of ['BIL','QQQ','VTI','IWM']){
    await page.selectOption('#fund',symbol);await run();
    assert.match(await answer.innerText(),new RegExp(symbol+' return'));
   }
   await page.selectOption('#mode','gross');await page.fill('#cost','15');await run();
   assert.match(await answer.innerText(),/4 allocations/);
   await page.locator('#policy').selectOption('cash');
   assert.equal(await page.locator('#matrix button.ok').count(),65);
   assert.deepEqual(errors,[]);
   await reopen(multi);
   await answer.getByText(/Verified runs · 2/).waitFor();
   assert.match(await answer.innerText(),/Matched runs · 2 of/);
   await page.close();
  }
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
