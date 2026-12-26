const {chromium}=require('playwright'),assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({channel:'chrome'});
 try{
  for(const width of [1280,390]){
   const page=await browser.newPage({viewport:{width,height:900}});
   const errors=[];page.on("pageerror",e=>errors.push(String(e)));
   page.setDefaultTimeout(6000);
   await page.goto(require("node:url").pathToFileURL(process.argv[2]).href);
   const answer=page.locator('#answer'),run=()=>page.locator('#form button').click();
   assert.deepEqual(errors,[]);
   assert.match(await answer.innerText(),/4 allocations/);
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   const [download]=await Promise.all([page.waitForEvent('download'),answer.getByText('Export comparison JSON').click()]);
   const result=JSON.parse(require('node:fs').readFileSync(await download.path(),'utf8'));
   assert.equal(result.strategy.log.length,4);
   assert.equal(result.control.log.length,1);
   console.log(width,result.strategy.nav,result.control.nav,result.strategy.fees);
   assert.equal(await page.locator('#years button').count(),10);
   await page.locator('#years button.hold').first().click();
   assert.match(await answer.innerText(),/Comparison blocked/);
   await page.getByRole('button',{name:'2019 ✓'}).click();
   assert.match(await answer.innerText(),/4 allocations/);
   await page.selectOption('#from','0');
   assert.equal(await answer.innerText(),'');
   await run();
   assert.match(await answer.innerText(),/Comparison blocked/);
   assert.equal(await page.locator('canvas').count(),0);
   await page.selectOption('#from','39');await run();
   assert.match(await answer.innerText(),/Choose a last/);
   await page.selectOption('#from','32');
   for(const symbol of ['BIL','QQQ','VTI','IWM']){
    await page.selectOption('#fund',symbol);await run();
    assert.match(await answer.innerText(),new RegExp(symbol+' return'));
   }
   await page.selectOption('#mode','gross');await page.fill('#cost','15');await run();
   assert.match(await answer.innerText(),/4 allocations/);
   await page.locator('#policy').selectOption('cash');
   assert.equal(await page.locator('#matrix button.ok').count(),65);
   assert.deepEqual(errors,[]);
   await page.close();
  }
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
