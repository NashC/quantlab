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
 let plan,stale=false,plans,history,release;
 const batch='c'.repeat(64),steps=[],years=[];
 const waiting=new Promise(resolve=>{release=resolve;});
 const a={ending_wealth:11000,cagr:.1,max_drawdown:.05,cost:3,turnover:1.35};
 await p.route("**/*",async r=>{
   const url=new URL(r.request().url()).pathname;
   if(url!=="/api/archive"){
     const file={"/archive":"archive.html","/archive.js":"archive.js","/archive_dashboard.js":"archive_dashboard.js","/studio.css":"explore_studio.css"}[url];
     return file?r.fulfill({path:path.resolve(__dirname,"../../src/quantlab/"+file)}):r.abort();
   }
   assert.equal(r.request().headers()["x-quantlab-token"],"__SESSION_TOKEN__");
   const v=r.request().postDataJSON();
   if(stale)return r.fulfill({status:400,json:{error:"Different checkpoint"}});
   if(v.action==="freeze"){
     plans=v.plans;
     return r.fulfill({json:{state:"FROZEN",batch,total:plans.length}});
   }
   if(v.action==="step"){
     assert.equal(v.batch,batch);
     steps.push(v.index);
     if(steps.length===1)await waiting;
     const {settings}=plans[v.index];
     const state=v.index===1?{state:"FAILED",error:"Trial failed"}:{state:"COMPLETE",sha256:id,accounts:{strategy:a}};
     return r.fulfill({json:{batch,index:v.index,total:plans.length,settings,...state}});
   }
   if(v.action==="qualify"){
     history=v.start_year;
     years.push(history);
     if(years.length===1)return r.fulfill({json:{state:"CHECKING",job:"test"}});
   }
   if(v.action==="status"||v.action==="qualify"){
     if(v.action==="status")assert.equal(v.job,"test");
     const instruments=Array.from({length:1000},(_,i)=>({code:"T"+i,state:"READY",venue:"NYSE",reasons:[],warnings:[]}));
     Object.assign(instruments[0],{code:"SPY",name:"Large cap index",asset_class:"Equity"});
     Object.assign(instruments[1],{name:"Treasury fund",asset_class:"Bond"});
     instruments[0].classification_review="identity_mismatch";
     instruments[1].direction="inverse";
     if(history===2025)instruments.pop();
     for(const x of instruments)x.grade="C";
     for(const x of instruments.slice(0,2))Object.assign(x,{confidence:"high",impact_bp:-1.5});
     const publication={policy:"us-etf-exploration-v1",responses:100,first:"2020",last:"2025",
        sessions:1509,grades:{C:instruments.length,D:1},confidence:{unknown:instruments.length-2},
        warnings:2,hygiene:{listings:instruments.length+1},actions:{checked:instruments.length}};
     instruments.push({code:"ZZZ",grade:"D",state:"BLOCKED",venue:"",reasons:["Gap <img>"],warnings:[]});
     return r.fulfill({json:{state:"READY",matrix:history===2025?"b".repeat(64):id,instruments,cached:true,publication,panel_bytes:1048576,
       review:{groups:[{cause:history===2025?"shortfall":"other",affected:1,sample:[{code:"ZZZ"}]}]}}});
   }
   if(v.action==="run"){
     assert.equal(v.matrix,id);
     assert.equal(v.symbols.length,1000);
     assert(!v.symbols.includes("ZZZ"));
     const spec=v.settings;
     if(spec.benchmark){
       assert.deepEqual(spec,{start_year:2021,end_year:2025,ranking:"momentum",lookback:252,fee_bp:5,
         frequency:"monthly",top_n:20,allocation:"inverse_volatility",cap_pct:10,cash_pct:0,benchmark:"SPY",
         min_dollar_volume:0,sma:200,positive:false,max_volatility:0,max_drawdown:0,delay:1});
     }else{
       assert.equal(spec.top_n,10);
       assert.equal(spec.ranking,"low_volatility");
       assert.equal(spec.min_dollar_volume,500000);
       assert.equal(spec.positive,true);
       assert.equal(spec.max_volatility,17);
       assert.equal(spec.max_drawdown,15);
       assert.equal(spec.delay,3);
       assert.equal(spec.allocation,"risk_parity");
       assert.equal(spec.cash_pct,5);
     }
     const {action,...details}=v;
     plan=details;
   }else assert.deepEqual(v,{action:"replay",sha256:id});
   const w=[10000,9500,11000],bench=plan.settings.benchmark;
   return r.fulfill({json:{state:"COMPLETE",sha256:id,plan,universe_size:1000,
     warning_summary:{funds:99,benchmark:Boolean(bench)},days:["2021-01-04","2021-01-05","2021-01-06"],accounts:{strategy:a,reset:a,hold:a,...(bench?{benchmark:a}:{})},wealth:{strategy:w,reset:w,hold:w,...(bench?{benchmark:w}:{})}}});
 });
 await p.goto(base+"/archive");
 await p.click("#qualify");
 await p.waitForSelector("#studio");
 await p.click("#exclusions summary");
 assert.match(await p.innerText("#causes"),/1 · other \(ZZZ\)/);
 assert.match(await p.innerText("#scope"),/1.00 MiB/);
 await p.selectOption("#grade","D");
 assert.equal(await p.locator("#funds input").count(),1);
 assert.ok(await p.isDisabled("#useMatches"));
 await p.selectOption("#grade","C");
 for(const kind of ["identity","exposure"]){
   await p.selectOption("#evidence",kind);
   assert.equal(await p.locator("#funds input").count(),1);
 }
 await p.selectOption("#evidence","material");
 assert.equal(await p.locator("#funds input").count(),2);
 await p.click("#useMatches");
 assert.equal(await p.innerText("#selected"),"2");
 await p.click("#clear");
 await p.selectOption("#grade","");
 await p.selectOption("#evidence","");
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
 await p.fill("#search","Treasury");
 await p.selectOption("#asset_class","Bond");
 assert.match(await p.innerText("#funds"),/Treasury fund/);
 assert.equal(await p.locator("#funds input").count(),1);
 await p.click("#portable summary");
 await p.fill("#universeName","Broad US");
 await p.click("#saveUniverse");
 const saved=await p.inputValue("#universeJson");
 assert.equal(JSON.parse(saved).symbols.length,1000);
 await p.click("#clear");
 await p.click("#loadUniverse");
 assert.equal(await p.innerText("#selected"),"1000");
 await p.fill("#universeJson",JSON.stringify({...JSON.parse(saved),symbols:["SPY","ZZZ"]}));
 await p.click("#loadUniverse");
 assert.match(await p.innerText("#universeStatus"),/ineligible/);
 assert.equal(await p.innerText("#selected"),"1000");
 await p.click("#preset");
 assert.match(await p.innerText("#ruleSummary"),/200-session SMA/);
 await p.fill("#benchmark","zzz");
 assert.ok(await p.isDisabled("#run"));
 await p.fill("#benchmark","spy");
 await p.click("#run");
 await p.waitForSelector("#results");
 assert.match(await p.innerText("#accounts"),/SPY/);
 assert.match(await p.innerText("#dataWarnings"),/99 of 1000 selected ETFs.*benchmark also/);
 await audit(p);
 await p.click("#defaults");
 await p.fill("#top_n","10");
 await p.check("#positive");
 await p.fill("#max_volatility","17");
 await p.fill("#max_drawdown","15");
 await p.selectOption("#delay","3");
 await p.selectOption("#allocation","risk_parity");
 await p.fill("#cash_pct","5");
 await p.selectOption("#ranking","low_volatility");
 await p.fill("#min_dollar_volume","500000");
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
 await p.selectOption("#start_year","2021");
 await p.check('#windows input[value="5"]');
 await p.check('#windows input[value="1"]');
 await p.click("#qualify");
 await p.waitForSelector("#studio");
 assert.deepEqual(years,[2021,2021,2025]);
 assert.match(await p.innerText("#periodChoice"),/999 eligible/);
 await p.click("#all");
 await p.click("#compare");
 await p.getByText(/excludes 1 selected/).waitFor();
 assert.equal(plans,undefined);
 await p.selectOption("#periodChoice","1");
 assert.match(await p.textContent("#causes"),/shortfall/);
 assert.equal(await p.innerText("#selected"),"0");
 await p.click("#common");
 assert.equal(await p.innerText("#selected"),"999");
 await p.click("#compare");
 await p.click("#pause");
 release();
 await p.getByText(/Paused after 1 of 6/).waitFor();
 assert.deepEqual(steps,[0]);
 assert.deepEqual(plans.map(x=>x.settings.ranking),Array(2).fill(["momentum","low_volatility","risk_adjusted"]).flat());
 assert.deepEqual(plans.map(x=>x.settings.start_year),[2021,2021,2021,2025,2025,2025]);
 for(const x of plans){
   assert.equal(x.settings.min_dollar_volume,500000);
   assert.equal(x.symbols.length,999);
   assert.deepEqual(x.symbols,plans[0].symbols);
   assert.equal(x.matrix,x.settings.start_year===2025?"b".repeat(64):id);
 }
 await p.reload();
 await p.fill("#batch",batch);
 await p.click("#resume");
 await p.getByText(/6 runs checked · 1 failed/).waitFor();
 assert.deepEqual(steps,[0,0,1,2,3,4,5]);
 assert.equal(await p.locator("#batchRows li").count(),6);
 assert.match(await p.innerText("#batchRows"),/Trial failed/);
 await audit(p);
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
