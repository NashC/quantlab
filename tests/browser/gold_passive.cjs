const {chromium}=require("playwright"),assert=require("node:assert/strict");
(async()=>{
 const browser=await chromium.launch({channel:"chrome"});
 try{
  for(const width of [1280,390]){
   const page=await browser.newPage({viewport:{width,height:850}});
   page.setDefaultTimeout(12000);
   const g=page.locator("#goldPanel");
   const label=name=>g.getByLabel(name);
   const button=name=>g.getByRole("button",{name,exact:true});
   await page.goto(process.argv[2]+"#goldPanel");
   await label("Data tier").selectOption("silver");
   await label("Gold strategy").selectOption("custom");
   await label("Gold comparison").selectOption("passive");
   await label(/Benchmark tickers/).fill("SPY");
   await label(/Optional tickers/).fill("SPY BIL");
   await label(/Target percentages/).fill("80 20");
   await label("First year").fill("2017");
   await label("Last year").fill("2017");
   await button("Run Silver comparison").click();
   await button("Save Silver result JSON").waitFor();
   const [file]=await Promise.all([page.waitForEvent("download"),button("Save Silver result JSON").click()]);
   if(process.env.EXPORT_DIR&&width===1280)await file.saveAs(process.env.EXPORT_DIR+"/passive.json");
   await page.reload();
   await label("Data tier").waitFor();
   await g.locator("input[type=file]").setInputFiles(await file.path());
   await g.getByText(/Silver replay matched/).waitFor();
   assert.equal(await label(/Benchmark tickers/).inputValue(),"SPY");
   await label("Gold market").selectOption("SA");
   await label(/Optional tickers/).fill("");
   await label(/Instrument and quote/).selectOption("Common Stock|BRL");
   await label("Gold strategy").selectOption("momentum_63");
   await label("Gold comparison").selectOption("volatility_63");
   await button("Run Silver comparison").click();
   await g.locator("#silverEvidence").waitFor();
   assert.match(await g.innerText(),/B3 marks/);
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   console.log("PASS",width);
   await page.close();
  }
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
