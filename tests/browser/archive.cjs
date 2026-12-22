"use strict";
const {chromium}=require("playwright"),assert=require("node:assert/strict");
const {audit}=require("./run.cjs");
const path=require("node:path");
const id="a".repeat(64),base="http://127.0.0.1:43617";
async function run(b,width,colorScheme){
 const p=await b.newPage({viewport:{width,height:900},colorScheme,isMobile:width<600});
 p.setDefaultTimeout(5000);
 const errors=[];
 p.on("pageerror",e=>errors.push(e.message));
 let plan,stale=false;
 await p.route("**/*",r=>{
   const url=new URL(r.request().url()).pathname;
   if(url!=="/api/archive"){
     const file={"/archive":"archive.html","/archive.js":"archive.js","/studio.css":"explore_studio.css"}[url];
     return file?r.fulfill({path:path.resolve(__dirname,"../../src/quantlab/"+file)}):r.abort();
   }
   assert.equal(r.request().headers()["x-quantlab-token"],"__SESSION_TOKEN__");
   const v=r.request().postDataJSON();
   if(stale)return r.fulfill({status:400,json:{error:"Different checkpoint"}});
   if(v.action==="qualify")return r.fulfill({json:{state:"CHECKING",job:"test"}});
   if(v.action==="status"){
     assert.equal(v.job,"test");
     const instruments=Array.from({length:1000},(_,i)=>({code:"T"+i,state:"READY",venue:"NYSE",reasons:[],warnings:[]}));
     instruments.push({code:"ZZZ",state:"BLOCKED",venue:"",reasons:["Gap <img>"],warnings:[]});
     return r.fulfill({json:{state:"READY",matrix:id,instruments,cached:true,
       review:{groups:[{cause:"other",affected:1,sample:[{code:"ZZZ"}]}]}}});
   }
   if(v.action==="run"){
     assert.equal(v.matrix,id);
     assert.equal(v.symbols.length,1000);
     assert(!v.symbols.includes("ZZZ"));
     assert.equal(v.settings.top_n,10);
     const {action,...details}=v;
     plan=details;
   }else assert.deepEqual(v,{action:"replay",sha256:id});
   const a={ending_wealth:11000,cagr:.1,max_drawdown:.05,cost:3,turnover:1.35};
   const w=[10000,9500,11000];
   return r.fulfill({json:{state:"COMPLETE",sha256:id,plan,universe_size:1000,
     days:["2021-01-04","2021-01-05","2021-01-06"],accounts:{strategy:a,reset:a,hold:a},wealth:{strategy:w,reset:w,hold:w}}});
 });
 await p.goto(base+"/archive");
 await p.click("#qualify");
 await p.waitForSelector("#studio");
 await p.click("#exclusions summary");
 assert.match(await p.innerText("#causes"),/1 · other \(ZZZ\)/);
 await p.click("#next");
 assert.match(await p.innerText("#summary"),/51–100/);
 await p.fill("#search","gap");
 assert.match(await p.innerText("#funds"),/Gap <img>/);
 assert.equal(await p.locator("#funds img").count(),0);
 assert.ok(await p.isDisabled("#funds input"));
 await p.fill("#search","T999");
 await p.click("#addMatches");
 assert.ok(await p.isDisabled("#run"));
 await p.click("#clear");
 await p.click("#all");
 await p.fill("#top_n","10");
 await p.click("#run");
 await p.waitForSelector("#results");
 assert.match(await p.innerText("#accounts"),/135.00%/);
 await audit(p);
 await p.selectOption("#start_year","2022");
 assert.ok(await p.isHidden("#studio"));
 assert.ok(await p.isHidden("#results"));
 await p.click("#replay");
 await p.waitForSelector("#results");
 assert.match(await p.innerText("#status"),/Replay verified/);
 stale=true;
 await p.click("#qualify");
 await p.getByText("Different checkpoint").waitFor();
 assert.ok(await p.isHidden("#results"));
 assert.deepEqual(errors,[]);
 await p.close();
 console.log("Passed archive",width,colorScheme);
}
(async()=>{
 const b=await chromium.launch({channel:"chrome"});
 try{for(const width of [1360,390,320])for(const theme of ["light","dark"])await run(b,width,theme);}
 finally{await b.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
