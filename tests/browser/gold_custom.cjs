const {chromium}=require("playwright"),assert=require("node:assert/strict");
(async()=>{
 const browser=await chromium.launch({channel:"chrome"});
 try{
  for(const width of [1280,390]){
   const page=await browser.newPage({viewport:{width,height:844}});
   page.setDefaultTimeout(14000);
   const errors=[];
   page.on("pageerror",e=>errors.push(String(e)));
   await page.goto(process.argv[2]);
   const g=page.locator("#goldPanel");
   const studies=g.getByLabel("Five- and ten-year equity studies");
   await studies.selectOption({label:await studies.locator("option").filter({hasText:"2011–2020"}).first().innerText()});
   await g.getByText("Run Gold comparison").click();
   await g.getByText("Adjust strategy").waitFor();
   await g.getByLabel("Gold strategy").selectOption("custom");
   await g.getByLabel("Target percentages").fill("40 30 20 10");
   await g.getByLabel("Maximum target").fill("35");
   await g.getByText("Run Gold comparison").click();
   await g.getByText(/positive weights within/).waitFor();
   await g.getByLabel("Maximum target").fill("40");
   await g.getByText("Run Gold comparison").click();
   await g.getByText("Trading cost sensitivity · unchanged signals").click();
   await g.getByText("Strategy CAGR").waitFor();
   await g.getByText("4 · Compare saved runs").click();
   await g.getByLabel(/Rank verified/).selectOption("sharpe");
   await g.getByText("Compare wealth and underwater periods").click();
   assert.equal(await g.getByText(/Worst 252 sessions/).count(),2);
   await g.getByLabel("Find a Gold experiment").fill("Custom weights");
   await g.getByText("Verify replay").click();
   await g.getByText(/Gold replay matched/).waitFor();
   assert.equal(await g.getByLabel("Maximum target").inputValue(),"40");
   await g.getByText(/AMZN 40% · ADBE 30%/).first().waitFor();
   await g.getByLabel("Optional tickers").fill("ADBE AMZN ORLY AZO");
   assert.equal(await g.getByLabel("Target percentages").inputValue(),"");
   assert.deepEqual(errors,[]);
   await page.close();
  }
 }finally{await browser.close()}
})();
