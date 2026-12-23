"use strict";
const {chromium}=require("playwright"),assert=require("node:assert/strict");
const {audit}=require("./run.cjs"),path=require("node:path");
async function run(b,width,colorScheme){
 const p=await b.newPage({viewport:{width,height:900},colorScheme,isMobile:width<600});
 p.setDefaultTimeout(5000);
 const errors=[],requests=[];
 p.on("pageerror",e=>errors.push(e.message));
 const receipt="d".repeat(64),settings={lookback:63,top:2,interval:21,fee_bp:5,minimum:0};
 const account={ending_cash:11000,ending_nav:11035,net_return:.1035,drawdown:-.034,fees:14,marks:[10000,10500,11035],
   first_purchase_session:"2024-04-03",last_session:"2025-12-31"};
 await p.route("**/*",async route=>{
   const req=route.request(),url=new URL(req.url()).pathname;
   if(url!=="/api/stock-study"){
     const file={"/stock-study":"stock_study.html","/stock_study.js":"stock_study.js"}[url];
     return file?route.fulfill({path:path.resolve(__dirname,"../../src/quantlab/"+file)}):route.abort();
   }
   assert.equal(req.headers()["x-quantlab-token"],"__SESSION_TOKEN__");
   requests.push(req.postDataJSON());
   if(req.postDataJSON().action==="preview")return route.fulfill({json:{
     first:"2024-04-02",last:"2025-12-19",decisions:21,fewest:2,most:90,shortfalls:0,
     counts:{selected_delisted:4},last_pass:["AA","BB"]}});
   if(req.postDataJSON().settings?.scope)return route.fulfill({json:{
     settings:req.postDataJSON().settings,receipt,changes:[],
     accounts:{ranked:account,matched_equal:account,matched_spy:account}}});
   if(requests.length===3)return route.fulfill({status:400,json:{error:"Changed source"}});
   return route.fulfill({json:{settings,receipt,accounts:{ranked:account,matched_equal:account,matched_spy:account},
      changes:[{decision:"2024-04-02",execution:"2024-04-03",target:["ABNB","PANW"],fee:5}]}});
 });
 await p.goto("http://127.0.0.1:43617/stock-study");
 await p.fill("[name=top]","2");
 await p.click("#study button");
 await p.waitForSelector("#results");
 assert.deepEqual(requests[0],{action:"run",settings});
 assert.match(await p.innerText("#metrics"),/10.35%/);
 await audit(p);
 await p.fill("[name=top]","4");
 assert.ok(await p.isHidden("#results"));
 await p.click("#open button");
 await p.waitForSelector("#results");
 assert.deepEqual(requests[1],{action:"replay",receipt});
 assert.equal(await p.inputValue("[name=top]"),"2");
 await p.click("#open button");
 await p.getByText("Changed source").waitFor();
 assert.ok(await p.isHidden("#results"));
 await p.click("#preview");
 await p.waitForSelector("#roster");
 assert.deepEqual(requests[3],{action:"preview",settings});
 assert.match(await p.innerText("#capacity"),/2–90 of 100/);
 await p.click("#roster summary");
 assert.equal(await p.innerText("#symbols"),"AA, BB");
 await audit(p);
 await p.fill("[name=minimum]","500");
 assert.ok(await p.isHidden("#roster"));
 assert.equal(await p.innerText("#capacity"),"");
 await p.uncheck(".choices input[value=BX]");
 await p.fill("#start","2024-01-02");
 await p.click("#study button");
 await p.waitForSelector("#results");
 assert.match(await p.innerText("#dates"),/^ABNB, BLDR, FICO, JBL, PANW, UBER ·/);
 assert.deepEqual(requests.at(-1).settings.scope,{symbols:["ABNB","BLDR","FICO","JBL","PANW","UBER"],
   start:"2024-01-02",end:"2025-12-31"});
 await p.click("#open button");
 await p.waitForFunction(()=>document.querySelector("#start").value==="2023-12-29");
 assert.ok(await p.isChecked(".choices input[value=BX]"));
 assert.deepEqual(errors,[]);
 await p.close();
}
(async()=>{
 const b=await chromium.launch({channel:"chrome"});
 try{for(const width of [1360,390,320])for(const theme of ["light","dark"])await run(b,width,theme);}
 finally{await b.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
