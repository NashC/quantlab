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
   await button("Load Silver example · Toronto 2013").click();
   assert.equal(await mode.inputValue(),"silver");
   await button("Run Silver comparison").click();
   const detail=panel.locator("#silverEvidence");
   await detail.waitFor();
   assert.match(await detail.innerText(),/Silver completed/);
   await detail.locator("summary").click();
   assert.equal(await detail.locator("details tbody tr").count(),2);
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   const [download]=await Promise.all([page.waitForEvent("download"),button("Save Silver result JSON").click()]);
   if(process.env.EXPORT_DIR&&width===1280)await download.saveAs(process.env.EXPORT_DIR+"/silver.json");
   await button("Run matching Gold control").click();
   await panel.getByText("Comparison blocked.",{exact:false}).first().waitFor();
   assert.equal(await mode.inputValue(),"gold");
   await page.reload();
   await mode.waitFor();
   await panel.locator("input[type=file]").setInputFiles(await download.path());
   await panel.getByText(/Silver replay matched/).waitFor();
   assert.equal(await mode.inputValue(),"silver");
   await mode.selectOption("gold");
   assert.equal(await detail.count(),0);
   await button("Load Silver example · US ETFs 2019").click();
   await button("Run Silver comparison").click();
   await detail.waitFor();
   assert.match(await detail.innerText(),/Silver completed/);
   await panel.getByLabel("First year").fill("2020");
   await panel.getByLabel("Last year").fill("2020");
   await panel.getByLabel("Gold schedule").selectOption("monthly");
   await button("Run Silver comparison").click();
   await detail.waitFor();
   assert.match(await detail.innerText(),/Both accounts are unchanged/);
   await button("Run matching Gold control").click();
   await button("Save Gold result JSON").waitFor();
   assert.equal(await mode.inputValue(),"gold");
   if(process.env.EXPORT_DIR&&width===1280){
    const [gold]=await Promise.all([page.waitForEvent("download"),button("Save Gold result JSON").click()]);
    await gold.saveAs(process.env.EXPORT_DIR+"/gold.json");
   }
   await mode.selectOption("silver");
   await panel.getByLabel("Gold market").selectOption("TO");
   assert.equal(await mode.inputValue(),"silver");
   await panel.getByLabel("Gold market").selectOption("XETRA");
   assert.equal(await mode.inputValue(),"gold");
   assert.equal(await mode.locator("option[value=silver]").getAttribute("disabled"),"");
   assert.deepEqual(errors,[]);
   console.log("Passed",width);
   await page.close();
  }
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
