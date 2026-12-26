"use strict";
const {chromium}=require("playwright"),assert=require("node:assert/strict");
(async()=>{
 const browser=await chromium.launch({channel:"chrome"});
 try{
  for(const width of [1280,390]){
   const page=await browser.newPage({viewport:{width,height:844}});
   const errors=[];
   page.on("pageerror",e=>errors.push(e.message));
   page.setDefaultTimeout(30000);
   await page.goto(process.argv[2]);
   const g=page.locator("#goldPanel");
   await g.locator(":scope > summary").click();
   await g.getByText(/markets with qualifying signals/).waitFor();
   const run=async()=>{
    await g.getByRole("button",{name:"Run Gold comparison"}).click();
    await g.getByRole("status").filter({hasText:/sessions ·/}).waitFor();
   };
   await run();
   assert.equal(await g.locator("table").first().locator("tbody tr").count(),2);
   console.log(width,await g.getByRole("status").innerText(),await g.locator("table").first().innerText());
   const download=page.waitForEvent("download");
   await g.getByText("Save Gold result JSON").click();
   const path=await (await download).path();
   const file=g.locator("input[type=file]");
   await file.setInputFiles(path);
   await g.getByText(/Gold replay matched/).waitFor();
   const bad=JSON.parse(require("node:fs").readFileSync(path));
   bad.report.accounts[0].nav+=1;
   bad.check=await page.evaluate(r=>signalMemoCheck(r),bad.report);
   await file.setInputFiles({name:"bad.json",mimeType:"application/json",buffer:Buffer.from(JSON.stringify(bad))});
   await g.getByText(/Gold replay differs/).waitFor();
   assert.equal(await g.locator("table").count(),0);
   await g.getByLabel("Gold comparison").selectOption("equal");
   await run();
   await g.getByText(/DYB.*Unresolved exit/).waitFor();
   assert.equal(await g.getByText("Save Gold result JSON").count(),0);
   await g.getByLabel("Gold comparison").selectOption("volatility_63");
   await g.getByLabel("Instrument and quote currency").selectOption("Common Stock|USD");
   await g.getByLabel("First year").fill("2013");
   await g.getByLabel("Last year").fill("2013");
   await g.getByLabel("Positions per ranked rule").fill("1");
   await g.getByLabel("Optional tickers").fill("NVE");
   await run();
   await g.getByText(/NVE.*Unresolved exit/).first().waitFor();
   await g.getByLabel(/estimate US cash/).check();
   await run();
   await g.getByText(/NVE.*assumed cash 23.75/).first().waitFor();
   assert.equal(await g.locator("table").first().locator("tbody tr").count(),2);
   await g.getByLabel("Instrument and quote currency").selectOption("ETF|USD");
   await g.getByLabel("First year").fill("2020");
   await g.getByLabel("Last year").fill("2020");
   await g.getByLabel("Optional tickers").fill("AAAU AADR AAXJ ACWI");
   await g.getByLabel("Gold strategy").selectOption("inverse_volatility");
   await g.getByLabel("Gold comparison").selectOption("risk_parity");
   await run();
   await g.getByText(/Risk parity · signal and fill history/).click();
   assert.match(await g.innerText(),/AAAU 36.71%/);
   await g.getByLabel("Gold strategy").selectOption("reversal_63");
   await g.getByLabel("Gold comparison").selectOption("equal");
   await run();
   await g.getByText("Save Gold result JSON").waitFor();
   await g.getByLabel("Gold market").selectOption("XETRA");
   assert.equal(await g.locator("table").count(),0);
   assert.equal(await g.getByLabel(/estimate US cash/).isChecked(),false);
   assert.deepEqual(errors,[]);
   await page.close();
  }
 }finally{await browser.close();}
})()
