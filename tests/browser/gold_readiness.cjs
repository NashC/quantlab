const {chromium}=require("playwright"),assert=require("node:assert/strict");
(async()=>{
 const b=await chromium.launch({channel:"chrome"});
 try{
  for(const width of [1280,390]){
   const page=await b.newPage({viewport:{width,height:850}});
   await page.goto(require("url").pathToFileURL(process.argv[2]).href);
   assert.equal(await page.locator("tbody tr").count(),2964);
   await page.getByLabel("Market").selectOption("US");
   await page.getByLabel("Asset").selectOption("ETF");
   await page.getByLabel("Outcome").selectOption("complete");
   assert.equal(await page.locator("tbody tr").count(),35);
   assert.equal(await page.locator("article b").first().innerText(),"35");
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   await page.close();
  }
 }finally{await b.close();}
})();
