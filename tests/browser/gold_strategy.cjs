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
   await g.getByLabel("Gold strategy").selectOption("momentum_63");
   await g.getByLabel("Ranked position weights").selectOption("risk_parity");
   await g.getByLabel("Minimum 63-session").fill("1000");
   await g.getByLabel("Maximum annualized").fill("500");
   await g.getByText("Run Gold comparison").click();
   await g.getByText("Compare 63, 126 and 252 sessions").click();
   await g.getByText("Sensitivity complete").waitFor();
   assert.equal(await g.locator("table").filter({hasText:"Control CAGR"}).filter({hasText:"Worst 252 sessions"}).locator("tbody tr").count(),9);
   await g.getByText("4 · Compare saved runs").click();
   await g.getByText("Verify replay").click();
   await g.getByText(/Gold replay matched/).waitFor();
   assert.equal(await g.getByLabel("Ranked position weights").inputValue(),"risk_parity");
   if(process.argv.includes("--periods")){
    const pick=g.getByLabel("Fixed baskets by period");
    assert.equal(await pick.locator("option").count(),121);
    await pick.selectOption({index:1});
    await g.getByText("Run Gold comparison").click();
    await g.getByText("Compare historical periods").click();
    await g.getByText("Period comparison complete").waitFor();
    const rows=g.locator("table").filter({hasText:"Control drawdown"}).locator("tbody tr");
    assert.equal(await rows.filter({hasText:"Complete"}).count(),3);
   }
   await g.getByText("Load dated US stock universe").click();
   assert.equal(await g.getByLabel("Minimum 63-session").inputValue(),"");
   assert.equal(await g.getByLabel("Ranked position weights").inputValue(),"equal");
   await g.getByText("Run Gold comparison").click();
   await g.getByText(/Comparison blocked/).waitFor();
   assert.deepEqual(errors,[]);
   console.log(width,"strategy and strict block passed");
   await page.close();
  }
 }finally{await browser.close();}
})();
