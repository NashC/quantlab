const {chromium}=require("playwright"),assert=require("node:assert/strict");
(async()=>{
 const b=await chromium.launch({channel:"chrome"});
 try{
  for(const width of [1280,390]){
   const p=await b.newPage({viewport:{width,height:880}});
   const errors=[];
   p.on("pageerror",e=>errors.push(e.message));
   p.setDefaultTimeout(60000);
   await p.goto(process.argv[2]+"#goldPanel");
   const g=p.locator("#goldPanel"),panel=g.locator("#marketInventory");
   await panel.locator("summary").click();
   await panel.getByText("Scan cached markets").click();
   await panel.getByLabel("Coverage market").waitFor();
   console.log(width,(await panel.innerText()).slice(0,295));
   assert.match(await panel.innerText(),/382,410 complete one-month paths/);
   assert.equal(await panel.getByLabel("Coverage market").locator("option").count(),25);
   await panel.getByLabel("Coverage market").selectOption("LSE");
   await panel.getByLabel("Coverage asset and currency").selectOption("ETF|GBP");
   await panel.getByLabel("Coverage year").selectOption("2020");
   assert.match(await panel.innerText(),/Excludes .*GBX/);
   await panel.getByLabel("Coverage asset and currency").selectOption("ETF|GBX");
   assert.match(await panel.innerText(),/Excludes .*GBP/);
   assert.equal(await g.getByLabel("Gold market").inputValue(),"US");
   await panel.getByLabel("Coverage market").selectOption("XETRA");
   assert.doesNotMatch(await panel.innerText(),/Excludes .*GBP/);
   await panel.getByLabel("Coverage year").selectOption("2019");
   await panel.getByText("Use this universe").click();
   assert.equal(await g.getByLabel("Gold market").inputValue(),"XETRA");
   assert.equal(await g.getByLabel("First year").inputValue(),"2019");
   assert(await g.getByLabel(/Require a single/).isChecked());
   assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   await g.getByText("Run Gold comparison").click();
   await g.getByRole("status").filter({hasText:/sessions ·/}).waitFor();
   console.log(await g.getByRole("status").innerText());
   assert.deepEqual(errors,[]);
   await p.close();
  }
 }finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
