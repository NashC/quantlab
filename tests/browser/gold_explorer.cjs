const {chromium}=require("playwright"),assert=require("node:assert/strict");
(async()=>{
 const b=await chromium.launch({channel:"chrome"});
 try{
 for(const width of [1280,390]){
 const p=await b.newPage({viewport:{width,height:840}}),errors=[];
 p.on("pageerror",e=>errors.push(e.message));
 p.on("request",r=>{if(!r.url().startsWith("file:"))errors.push(r.url())});
 await p.goto(require('url').pathToFileURL(process.argv[2]).href);
 await p.waitForSelector("tbody tr",{timeout:6000});
 console.log(width,await p.innerText("#status"),errors);
 assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 await p.fill("#query","SPY");
 assert.match(await p.innerText("#explain"),/2020-03-20/);
 await p.fill("#query","SPYG");
 await p.selectOption("#rank","10");
 const file=p.waitForEvent("download",{timeout:3000});
 await p.click("#save");
 const csv=require("fs").readFileSync(await (await file).path(),"utf8");
 assert.ok(csv.includes('"SPYG"'));
 await p.fill("#query","");
 await p.selectOption("#market","XETRA");
 await p.selectOption("#month","2020-01");
 await p.waitForFunction(()=>document.querySelector("#status").textContent.includes("2020-01-02"));
 await p.selectOption("#unit","EUR");
 await p.fill("#query","SPY5");
 assert.equal(await p.locator("tbody tr").count(),0);
 await p.uncheck("#cash");
 assert.equal(await p.locator("tbody tr").count(),1);
 assert.deepEqual(errors,[]);
 await p.close();
 }
 }finally{await b.close()}
})()
