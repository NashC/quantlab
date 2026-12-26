const {chromium}=require("playwright"),assert=require("node:assert/strict"),fs=require("node:fs");
(async()=>{
 const browser=await chromium.launch({channel:"chrome"});
 try{
  for(const width of [1280,390]){
   const p=await browser.newPage({viewport:{width,height:880}});
   const errors=[];p.on("pageerror",e=>errors.push(String(e)));p.setDefaultTimeout(6000);
   const start=Date.now();
   await p.goto(require("node:url").pathToFileURL(process.argv[2]).href+"#etf");
   const answer=p.locator("#answer");
   await answer.getByText(/strict dated universe/).waitFor();
   const cold=Date.now()-start;
   assert.equal(await p.locator("#mode option").count(),1);
   assert.match(await p.locator("#funnel").innerText(),/359 \/ 3280/);
   await p.locator("#funnel summary").click();
   assert.equal(await p.locator("#funnel option").count(),120);
   await p.selectOption("#funnel select","0");
   assert.match(await p.locator("#funnel").innerText(),/2011-01-03/);
   assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   const ms=await p.evaluate(()=>{
    const form=document.querySelector("#form"),t=performance.now();
    for(let i=0;i<5;i++)form.requestSubmit();
    return (performance.now()-t)/5;
   });
   const [download]=await Promise.all([p.waitForEvent("download"),answer.getByText("Export comparison JSON").click()]);
   const bytes=fs.readFileSync(await download.path());
   if(process.env.QL_ETF_TEST&&width===1280)await download.saveAs(process.env.QL_ETF_TEST);
   console.log(width,cold,ms,JSON.parse(bytes).settings);
   await answer.getByText("Save in this browser").click();
   await answer.getByText("Saved in this browser").waitFor();
   await p.locator("#years .hold").first().click();
   assert.match(await answer.innerText(),/Comparison blocked/);
   await p.reload();
   await p.getByText("Saved comparisons",{exact:true}).click();
   await p.locator("#savedRuns button").first().click();
   await answer.getByText(/Saved run verified/).waitFor();
   await p.getByRole("button",{name:"US stocks"}).click();
   await p.locator("#qualifiedRuns summary").waitFor();
   await p.locator("#reopen").setInputFiles({name:"etf.json",mimeType:"application/json",buffer:bytes});
   await answer.getByText(/Replay rejected/).waitFor();
   await p.getByRole("button",{name:"US ETFs"}).click();
   await p.locator(".fundView #answer").waitFor();
   await p.locator("#reopen").setInputFiles({name:"etf.json",mimeType:"application/json",buffer:bytes});
   await answer.getByText(/Replay matched/).waitFor();
   assert.deepEqual(errors,[]);await p.close();
  }
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
