const {chromium}=require("playwright"),assert=require("node:assert/strict");
(async()=>{
 const browser=await chromium.launch({channel:"chrome"});
 try{
  for(const width of [1280,390]){
   const page=await browser.newPage({viewport:{width,height:850}});
   page.setDefaultTimeout(8000);
   const errors=[];
   page.on("pageerror",e=>errors.push(e.message));
   await page.goto(process.argv[2]+"#goldPanel");
   const international=process.argv.includes("--international"),globalGrid=process.argv.includes("--global"),swiss=process.argv.includes("--swiss"),count=globalGrid?227:swiss?16:international?48:32;
   const box=page.locator(globalGrid?"#globalIntervals":swiss?"#swissIntervals":international?"#marketIntervals":"#intervalPilot");
   await box.locator("summary").first().click();
   const pick=box.getByLabel("Interval configuration");
   await box.getByText(/Momentum minus/).waitFor();
   assert.equal(await pick.locator("option").count(),count);
   for(let i=0;i<count;i++){
    await pick.selectOption({index:i});
    assert.match(await box.innerText(),/Momentum minus/);
    if(swiss)assert.match(await box.innerText(),/inside interval|strict anchor/);
   }
   const bp=box.getByLabel(/Interval cost/);
   await bp.fill("0");
   assert.match(await box.innerText(),/fees 0.00%/);
   await bp.fill("101");
   assert.doesNotMatch(await box.innerText(),/Momentum minus/);
   await bp.fill("5");
   assert.match(await box.innerText(),/Momentum minus/);
   assert.equal(await page.getByLabel("Data tier").inputValue(),"gold");
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   assert.deepEqual(errors,[]);
   console.log(count,"interval matches",width);
   await page.close();
  }
 } finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
