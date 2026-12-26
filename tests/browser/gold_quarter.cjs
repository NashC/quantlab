const {chromium}=require('playwright'),assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({channel:'chrome'});
 try{
  for(const width of [1280,390]){
   const p=await browser.newPage({viewport:{width,height:860}});
   const errors=[];p.on('pageerror',e=>errors.push(String(e)));
   await p.goto(require('node:url').pathToFileURL(process.argv[2]).href);
   for(const [policy,total] of [['strict',63],['cash',65],['gross',70]]){
    await p.locator('#policy').selectOption(policy);
    assert.equal(await p.locator('button').count(),200);
    assert.equal(await p.locator('button.ok').count(),total);
    await p.locator('button.hold').first().click();
    assert.match(await p.locator('#detailText').innerText(),/withheld/);
    await p.locator('button.ok').first().click();
    assert.match(await p.locator('#stats').innerText(),/Net return/);
    assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   }
   assert.deepEqual(errors,[]); console.log(width,'passed');
   await p.close();
  }
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
