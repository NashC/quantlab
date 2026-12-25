const {chromium}=require("playwright"),assert=require("node:assert/strict");
const {pathToFileURL}=require("node:url");
(async()=>{
 const browser=await chromium.launch({channel:"chrome"});
 try{
  for(const width of [390,1280]){
   const page=await browser.newPage({viewport:{width,height:844}});
   const errors=[];
   page.on("pageerror",e=>errors.push(String(e)));
   await page.goto(pathToFileURL(process.argv[2]).href);
   const text=await page.locator("body").innerText();
   for(const value of ["584,691","10,246","1,139","557","17.3%","514 of 2,964","1,345","1,073"])
    assert.ok(text.includes(value),value);
   await page.selectOption("#asset","ETF");
   assert.match(await page.locator("#report").innerText(),/3,132/);
   await page.selectOption("#venue","US");
   assert.equal(await page.locator("#report tbody tr").count(),1);
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   assert.deepEqual(errors,[]);
   await page.close();
  }
 }finally{await browser.close()}
})();
