"use strict";
const assert=require("node:assert/strict");
const {chromium}=require("playwright");
(async()=>{
 const revised=process.argv.includes("--resolved");
 const browser=await chromium.launch({channel:"chrome"});
 try{
  for(const width of [1280,390]){
   const page=await browser.newPage({viewport:{width,height:850}});
   const errors=[];
   page.on("pageerror",e=>{console.error(e.message);errors.push(e.message);});
   page.on("response",r=>{if(r.status()>=400)console.log(r.status(),r.url());});
   page.setDefaultTimeout(8000);
   await page.goto(process.argv[2]);
   const counts=page.locator("#endpoints .epCounts");
   async function verify(n,s,r,b){
    assert.equal(await counts.innerText(),n+" requests · "+s+" screened · "+r+" need review · "+b+" blocked");
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
   }
   const choose=(field,value)=>page.selectOption("#ep"+field,value);
   await verify(...(revised?[494,61,74,359]:[494,57,75,362]));
   assert.equal(await page.locator("#epPlan option").count(),revised?61:57);
   await choose("Status","review");
   await choose("Reason","split review");
   assert.equal(await page.locator("#epPlan option").count(),revised?17:18);
   await choose("Reason","extreme daily return");
   assert.equal(await page.locator("#epPlan option").count(),revised?56:53);
   await page.locator("#endpoints summary").filter({hasText:"Inspect flagged results"}).click();
   await page.locator("#endpoints summary").filter({hasText:"Inspect the holdings"}).click();
   await verify(...(revised?[494,61,74,359]:[494,57,75,362]));
   await choose("Status","screened");
   assert(await page.isDisabled("#epReason"));
   assert.equal(await page.inputValue("#epReason"),"");
   const plan=await page.inputValue("#epPlan");
   await choose("Scenario","strict");
   assert.equal(await page.inputValue("#epPlan"),plan);
   await verify(...(revised?[494,19,23,452]:[494,18,24,452]));
   await choose("Scenario","archive");
   await verify(...(revised?[494,30,40,424]:[494,29,41,424]));
   await choose("Scenario","regional");
   await verify(...(revised?[494,30,40,424]:[494,29,41,424]));
   await choose("Scenario","endpoint");
   await choose("Status","screened");
   await choose("Market","LSE");
   await verify(80,12,7,61);
   await choose("Quote","EUR");
   await choose("Asset","ETF");
   await verify(10,0,0,10);
   assert(await page.isDisabled("#epPlan"));
   const reset=page.getByRole("button",{name:"Reset filters",exact:true});
   await reset.first().click();
   await choose("Market","US");
   await verify(...(revised?[20,1,7,12]:[20,0,5,15]));
   await choose("Status","review");
   assert.equal(await page.locator("#endpoints details details[open]").count(),0);
   await reset.first().click();
   await choose("Market","TO");
   await choose("Status","blocked");
   await choose("Asset","Common Stock");
   await choose("Year","2020");
   await choose("Quote","CAD");
   const text=await page.locator("#endpointBody").innerText();
   assert(text.includes("Comparison blocked")&&text.includes("split review")&&!text.includes("Quarterly net returns"));
   await verify(1,0,0,1);
   assert.deepEqual(errors,[]);
   console.log("PASS",width);
   await page.close();
  }
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
