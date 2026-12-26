const {chromium}=require("playwright"),assert=require("node:assert/strict");
(async()=>{
 const browser=await chromium.launch({channel:"chrome"});
 try{
  for(const width of [1280,390]){
   const page=await browser.newPage({viewport:{width,height:844}});
   page.setDefaultTimeout(12000);
   const errors=[];
   page.on("pageerror",e=>errors.push(String(e)));
   await page.goto(process.argv[2]);
   const g=page.locator("#goldPanel");
   await g.getByLabel("Five-year ETF basket examples").selectOption({index:1});
   await g.getByText("Build and reuse a portfolio").click();
   await g.getByLabel("Configuration name").fill("Treasury "+width);
   await g.getByText("Save current setup").click();
   await g.getByText(/Saved setup/).waitFor();
   await page.reload();
   await g.getByText("Build and reuse a portfolio").click();
   await g.getByLabel("Saved portfolio setups").selectOption({label:"Treasury "+width});
   assert.equal(await g.getByLabel("First year").inputValue(),"2011");
   await g.getByText("Run Gold comparison").click();
   await g.getByText("Adjust strategy").waitFor();
   await g.getByLabel("Gold strategy").selectOption("volatility_63");
   await g.getByText("Save current setup").click();
   await g.getByText(/Choose another name/).waitFor();
   await g.getByText("Run Gold comparison").click();
   await g.getByText("Adjust strategy").waitFor();
   await g.getByText("4 · Compare saved runs").click();
   await g.getByText("Compare wealth and underwater periods").click();
   await g.getByLabel("Portfolio chart").selectOption("loss");
   await g.getByLabel("Comparison session").fill("1");
   await g.getByText(/Control · Equal eligible universe · -0.05%/).waitFor();
   await g.getByLabel(/Equity basket screen/).selectOption({index:1});
   await g.getByText("Run Gold comparison").click();
   await g.getByText(/Some requested tickers lacked/).waitFor();
   await page.goto(new URL("/data-quality",process.argv[2]).href);
   await page.getByText(/1,029 blocked paths/).waitFor();
   await page.selectOption("#venue","TO");
   assert.equal(await page.locator("#leads tbody td").first().textContent(),"TO");
   assert.deepEqual(errors,[]);
   await page.close();
  }
 }finally{await browser.close()}
})();
