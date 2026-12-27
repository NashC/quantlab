const {chromium}=require("playwright"),assert=require("node:assert/strict");
(async()=>{
 const browser=await chromium.launch({channel:"chrome"});
 try{
  for(const width of [1280,390]){
   const page=await browser.newPage({viewport:{width,height:850}});
   page.setDefaultTimeout(7000);
   const errors=[];
   page.on("pageerror",e=>errors.push(e.message));
   await page.goto(process.argv[2]+"#goldPanel");
   const box=page.locator("#goldPanel");
   const field=name=>box.getByLabel(name).first();
   await field("Gold market").selectOption("AU");
   await field("Instrument and quote currency").selectOption("ETF|AUD");
   for(const key of ["First year","Last year"])await field(key).fill("2012");
   await field("Positions per ranked rule").fill("5");
   const flex=box.getByLabel(/Allow fewer positions/);
   assert(!await flex.isChecked());
   await flex.check();
   const unique=box.getByLabel(/Require a single identified ISIN/);
   assert(await unique.isChecked() && await unique.isDisabled());
   await field("Gold schedule").selectOption("quarterly");
   const run=box.getByRole("button",{name:"Run Gold comparison",exact:true});
   await run.click();
   await box.getByText(/Below the cap at/).waitFor();
   await flex.uncheck();
   assert(await unique.isEnabled());
   assert.equal(await box.getByText(/Below the cap at/).count(),0);
   await run.click();
   await box.getByText(/Only .* eligible\. No substitution/).first().waitFor();
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   assert.deepEqual(errors,[]);
   console.log("Flexible and fixed",width);
   await page.close();
  }
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
