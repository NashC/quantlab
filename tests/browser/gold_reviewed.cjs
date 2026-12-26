"use strict";
// Supply an isolated Lab launched with the reviewed cash package.
const {chromium}=require("playwright"),assert=require("node:assert/strict");
(async()=>{
 const browser=await chromium.launch({channel:"chrome"});
 try{
  for(const width of [1280,390]){
   const page=await browser.newPage({viewport:{width,height:844}});
   page.setDefaultTimeout(12000);
   await page.goto(process.argv[2]);
   const g=page.locator("#goldPanel");
   if(!await g.evaluate(e=>e.open))await g.locator("summary").click();
   await g.getByText(/Reviewed cash mode/).waitFor();
   if(process.argv.includes("--expanded")){
    const tab=g.getByText(/Issuer evidence · expanded signals/);
    await tab.click();
    await g.getByText(/991 added listing-months · 318 pairs · 12 newly complete · 2 newly blocked/).waitFor();
    await g.getByText(/Expanded · Net return/).waitFor();
    await g.getByLabel("Issuer trial").selectOption({index:12});
    await g.getByText(/Expanded · Blocked · EXV6 · 2013-10-15/).waitFor();
    await tab.click();
   }
   if(process.argv.includes("--calendar")){
    await g.getByText(/Calendar trials · Bangkok/).click();
    const result=g.getByText(/Recovered · 241 sessions/);
    const first=await result.innerText();
    assert.match(first,/9 calendar marks/);
    await g.getByText(/Fees per 10,000 PHP .*720 daily position returns/).waitFor();
    await g.getByText("Signal and trade dates").click();
    assert.equal(await g.getByText("Signal and trade dates").locator("..").locator("p").count(),12);
    await g.getByLabel("Trial cost per side (bp)").fill("100");
    assert.notEqual(await result.innerText(),first);
    await g.getByLabel("Trial market").selectOption("RO");
    await g.getByText(/Blocked .*Only 0 eligible/).first().waitFor();
    assert.equal(await result.count(),0);
    await g.getByLabel("Trial market").selectOption("BK");
    await g.getByText(/Blocked .*BFIT/).first().waitFor();
   }
   if(process.argv.includes("--recovery")){
    await g.getByText("Calendar replay · Philippines 2020").click();
    const cost=g.getByLabel("Cost per side (basis points)",{exact:true});
    const result=g.getByText(/241 trading days/);
    const initial=await result.innerText();
    await cost.fill("0");
    assert.notEqual(await result.innerText(),initial);
    await cost.fill("101");
    await g.getByText("Enter a cost from 0 to 100 bp.").waitFor();
    await cost.fill("5");
    assert.equal(await result.innerText(),initial);
    await g.getByText("Rebalance dates and holdings").click();
    assert.equal(await result.locator("..").locator("details p").count(),12);
   }
   const choose=g.getByLabel(/Previously complete/);
   if(process.argv.includes("--guided")){
    const option=await choose.locator("option").filter({hasText:"TO · ETF · CAD · 2011–2013 · monthly"}).innerText();
    await choose.selectOption({label:option});
    assert.equal(await g.getByLabel("Last year").inputValue(),"2013");
    await g.getByText("2 · Inspect signals").click();
    await g.getByText(/36 decisions/).waitFor();
    await g.getByText("3 · Run and compare").click();
    await g.getByText("Save Gold result JSON").waitFor();
    await g.getByText("4 · Compare saved runs").click();
    await g.getByText("Explore account paths").first().click();
    await g.getByLabel("Trading session").first().fill("10");
    await g.getByText(/Session 10 · Strategy/).waitFor();
    await g.getByLabel(/Rank verified/).selectOption("drawdown");
    await g.getByText(/Experiment library · 1 run/).click();
   }
   if(process.argv.includes("--mvp")){
    await g.getByLabel("Gold market").selectOption("US");
    await g.getByLabel("Instrument and quote currency").selectOption("ETF|USD");
    await g.getByLabel("First year").fill("2016");
    await g.getByLabel("Last year").fill("2020");
    await g.getByLabel(/Optional tickers/).fill("SPY XLB XLF XLK XLI XLY XLE XLU XLV XLP");
    await g.getByText("Check signal coverage").click();
    await g.getByText(/60 decisions/).waitFor();
    await g.getByText(/dates lack requested tickers/).waitFor();
    await g.getByText("Dated signal coverage").click();
    assert.equal(await g.locator("details").filter({hasText:"Dated signal coverage"}).locator("p").count(),60);
    const query=g.getByLabel(/Search completed presets/);
    await query.fill("PA 2014 quarterly");
    assert.ok(await choose.locator("option").count()>1);
    await query.fill("");
   }
   if(process.argv.includes("--combined")){
    const paris=await choose.locator("option").filter({hasText:"PA · ETF · EUR · 2014 · quarterly"}).innerText();
    await choose.selectOption({label:paris});
    await g.getByText("Run Gold comparison").click();
    await g.getByText("Documented holiday returns used").waitFor();
    const download=page.waitForEvent("download");
    await g.getByText("Save Gold result JSON").click();
    const file=await (await download).path();
    await g.locator("input[type=file]").setInputFiles(file);
    await g.getByText(/Gold replay matched/).waitFor();
   }
   const label=await choose.locator("option").filter({hasText:"OL · Common Stock · NOK · 2013 · monthly"}).innerText();
   await choose.selectOption({label});
   await g.getByText("Run Gold comparison").click();
   await g.getByText(/Reviewed cash used/).waitFor();
   const downloaded=page.waitForEvent("download");
   await g.getByText("Save Gold result JSON").click();
   const path=await (await downloaded).path();
   const receipt=JSON.parse(require("node:fs").readFileSync(path,"utf8"));
   const notes=receipt.report.reviewedCash.flat();
   assert.ok(notes.length>0);
   assert.ok(notes.every(e=>e.day==="2013-04-26"&&e.amount===1.5&&e.code==="SRBNK"&&e.sources.length===2));
   const input=g.locator("input[type=file]");
   await input.setInputFiles(path);
   await g.getByText(/Gold replay matched/).waitFor();
   if(process.argv.includes("--mvp")){
    const fresh=await browser.newPage({viewport:{width,height:844}});
    if(process.argv.includes("--workspace")){
     await g.locator("p").filter({hasText:process.argv.includes("--guided")?/Saved locally · [34] recipes/:"Saved locally · 2 recipes"}).waitFor({state:"attached"});
     await fresh.goto(new URL("/data-quality",process.argv[2]).href);
     if(process.argv.includes("--insights")){
      assert.equal(await fresh.locator("#deliveries canvas").count(),3);
      await fresh.locator("#deliveries [role]").first().waitFor();
     }
     if(process.argv.includes("--guided"))await fresh.getByText(/Verified deliveries · US signal coverage/).waitFor();
     await fresh.getByText(/521 completions/).waitFor();
     await fresh.getByText(/584,691/).first().waitFor();
    }
    await fresh.goto(process.argv[2]);
    const clean=fresh.locator("#goldPanel");
    await clean.getByText(/Reviewed cash mode/).waitFor();
    if(process.argv.includes("--workspace")){
     await clean.getByText("Experiment library · 0 runs").click();
     await clean.getByText(/Restore and verify · OL/).click();
    }else await clean.locator("input[type=file]").setInputFiles(path);
    await clean.getByText(/Gold replay matched/).waitFor();
    await clean.getByText("Experiment library · 1 run").waitFor();
    await fresh.close();
    await g.getByText(process.argv.includes("--guided")?"Experiment library · 3 runs":"Experiment library · 2 runs").click();
    await g.getByLabel("Find a Gold experiment").fill("NOK");
    await g.getByText("Duplicate settings").click();
    assert.equal(await g.getByLabel("First year").inputValue(),"2013");
    await g.getByText("Verify replay").click();
    await g.getByText(/Gold replay matched/).waitFor();
   }
   notes[0].amount=0;
   await input.setInputFiles({name:"changed.json",mimeType:"application/json",buffer:Buffer.from(JSON.stringify(receipt))});
   await g.getByText(/Changed report/).waitFor();
   if(process.argv.includes("--insights")){
    await g.getByText("Risk, return and trading comparison").click();
    await g.getByText("Drawdown depth",{exact:true}).first().waitFor();
    const basket=g.getByLabel("Five-year ETF basket examples");
    assert.equal(await basket.locator("option").count(),13);
    await basket.selectOption({index:1});
    await g.getByText("3 · Run and compare").click();
    await g.getByText("Adjust strategy").waitFor();
    await g.getByText(/Strategy minus control/).waitFor();
    assert.equal(await g.getByLabel("Last year").inputValue(),"2015");
    await g.getByText("Adjust strategy").click();
    await g.getByLabel("Trading cost per side (bp)").fill("10");
    assert.equal(await g.getByText("Adjust strategy").count(),0);
   }
   await page.close();
  }
 }finally{await browser.close();}
})();
