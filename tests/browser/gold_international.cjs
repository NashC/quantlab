"use strict";
const assert=require("node:assert/strict"),{chromium}=require("playwright");
(async()=>{
 const browser=await chromium.launch({channel:"chrome"});
 try{
  for(const width of [1280,390]){
   const page=await browser.newPage({viewport:{width,height:850}});
   page.setDefaultTimeout(10000);
   const errors=[];
   page.on("pageerror",e=>{errors.push(e.message);console.error(e.message);});
   const panel=page.locator("#goldPanel"),mode=panel.getByLabel("Data tier");
   const button=name=>panel.getByRole("button",{name,exact:true});
   await page.goto(process.argv[2]+"#goldPanel");
   await mode.waitFor();
   assert.equal(await mode.inputValue(),"gold");
   const coverage=panel.locator("#worldCoverage");
   await coverage.locator("summary").click();
   assert.match(await coverage.innerText(),/3624 tested/);
   const expand=coverage.getByLabel("Show all evidence groups");
   assert.match(await coverage.innerText(),/Showing 10 of/);
   await expand.check();
   assert.doesNotMatch(await coverage.innerText(),/Showing 10 of/);
   await coverage.getByLabel("Coverage market").selectOption("SW");
   assert.match(await coverage.innerText(),/408 tested.*38 Gold.*51 with Silver/);
   assert.match(await coverage.innerText(),/up to 45 pairs/);
   assert.match(await coverage.innerText(),/11 gained · 6 lost/);
   await coverage.locator("summary").click();
   const examples=panel.getByLabel("International Silver examples");
   assert.equal(await examples.locator("option").count(),147);
   await examples.selectOption("0");
   assert.equal(await mode.inputValue(),"silver");
   await button("Run Silver comparison").click();
   await panel.getByText("Silver completed a comparison blocked under Gold.").waitFor();
   for(const [venue,asset,year,tier] of [["LSE","Common Stock|EUR",2017,"silver"],["SA","ETF|BRL",2019,"dividends"]]){
    await panel.getByLabel("Gold market").selectOption(venue);
    await panel.getByLabel(/Instrument and quote/).selectOption(asset);
    await mode.selectOption(tier);
    for(const label of ["First year","Last year"])await panel.getByLabel(label).fill(String(year));
    await panel.getByLabel("Positions per ranked rule").fill("1");
    await panel.getByLabel("Gold schedule").selectOption("monthly");
    await button("Run Silver comparison").click();
    const detail=panel.locator("#silverEvidence");
    await detail.waitFor();
    assert.match(await detail.innerText(),/Silver completed/);
    assert.match(await detail.innerText(),/Payments/);
    const [file]=await Promise.all([page.waitForEvent("download"),button("Save Silver result JSON").click()]);
    await button("Run matching Gold control").click();
    await panel.getByText("Comparison blocked.",{exact:false}).first().waitFor();
    assert.equal(await mode.inputValue(),"gold");
    await page.reload();
    await mode.waitFor();
    await panel.locator("input[type=file]").setInputFiles(await file.path());
    await panel.getByText(/Silver replay matched/).waitFor();
    assert.equal(await mode.inputValue(),tier);
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   }
   assert.deepEqual(errors,[]);
   console.log("Passed",width);
   await page.close();
  }
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
