"use strict";
const {chromium}=require("playwright");
const assert=require("node:assert/strict");
const {audit}=require("./run.cjs");
const path=require("node:path");

const fill={counts:{liquid:12,passing:5,selected:2,invested:2},decision:"2024-12-30",fill:"2024-12-31",cash:0.25,fee:3.14,turnover:.7,
  positions:[{symbol:"BBB",weight:.25,trade:2500,risk:-.1},
             {symbol:"AAA",weight:.5,trade:5000,risk:1.1}]};
const data={
  plan:{settings:{benchmark:"SPY"}},days:["2024-12-31","2025-01-02","2025-01-03"],
  wealth:{strategy:[9900,11000,9900],reset:[10000,12000,9600],
          hold:[10000,10000,10000],benchmark:[9750,10000,10725]},
  fills:3,detail_stride:2,
  rebalances:[fill,{...fill,fill:"2025-01-03",decision:"2025-01-02",cash:0,
    positions:[{symbol:"BBB",weight:0,trade:-2500,risk:null},
               ...Array.from({length:30},(_,i)=>({symbol:"ETF"+i,weight:1/30,risk:1/30,trade:300}))]}]
};

async function run(browser,width,colorScheme){
  const page=await browser.newPage({viewport:{width,height:900},colorScheme,isMobile:width<600});
  page.setDefaultTimeout(5000);
  const errors=[];
  page.on("pageerror",e=>errors.push(e.message));
  await page.route("**/*",route=>{
    const url=new URL(route.request().url()).pathname;
    if(url==="/archive.js") return route.fulfill({contentType:"text/javascript",body:""});
    const file={"/archive":"archive.html","/archive_dashboard.js":"archive_dashboard.js",
      "/studio.css":"explore_studio.css"}[url];
    return file?route.fulfill({path:path.resolve(__dirname,"../../src/quantlab/"+file)}):route.abort();
  });
  await page.goto("http://127.0.0.1:43617/archive");
  const show=value=>page.evaluate(d=>{
    document.getElementById("results").hidden=false;
    window.archiveDashboard(d,document.getElementById("archiveDashboard"));
  },value);
  await show(data);
  const dashboard=page.locator("#archiveDashboard");
  const button=name=>dashboard.getByRole("button",{name,exact:true});
  const slider=dashboard.getByRole("slider");
  const annual=dashboard.getByRole("table",{name:"Annual net returns"});
  const trades=dashboard.getByRole("table",{name:"Rebalance details"});
  assert.equal(await dashboard.locator("svg polyline").count(),4);
  assert.match(await dashboard.innerText(),/10.00% from 2025-01-02 to 2025-01-03 · Unrecovered/);
  assert.deepEqual(await annual.locator("tbody tr").nth(0).locator("td").allTextContents(),
    ["-1.00%","0.00%","0.00%","-2.50%"]);
  assert.deepEqual(await annual.locator("tbody tr").nth(1).locator("td").allTextContents(),
    ["0.00%","-4.00%","0.00%","10.00%"]);
  await button("Drawdown").click();
  assert.match(await slider.getAttribute("aria-valuetext"),/2025-01-03 · Strategy -10.00%, Reset -20.00%/);
  await slider.press("Home");
  assert.match(await slider.getAttribute("aria-valuetext"),/2024-12-31 · Strategy -1.00%/);
  await button("Wealth").click();
  assert.match(await slider.getAttribute("aria-valuetext"),/Strategy \$9,900.00/);
  assert.match(await dashboard.innerText(),/Sampled ledger · 2 of 3/);
  assert.equal(await trades.locator("tbody tr").count(),25);
  await button("Next holdings").click();
  assert.equal(await trades.locator("tbody tr").count(),6);
  await dashboard.getByRole("searchbox").fill("bbb");
  assert.deepEqual(await trades.locator("td").allTextContents(),["0.00%","-$2,500.00","—"]);
  await dashboard.getByRole("searchbox").fill("");
  await dashboard.getByLabel("Execution close").selectOption("0");
  await dashboard.getByLabel("Sort by").selectOption("risk");
  assert.match(await dashboard.innerText(),/12 liquid · 5 passed filters · 2 selected · 2 invested/);
  assert.deepEqual(await trades.locator("tbody th").allTextContents(),["AAA","BBB"]);
  assert.deepEqual(await trades.locator("td").allTextContents(),
    ["50.00%","+$5,000.00","110.00%","25.00%","+$2,500.00","-10.00%"]);
  assert.match(await dashboard.innerText(),/Cash 25.00% · Fee \$3.14 · Turnover 70.00%/);
  await audit(page);
  await show({...data,rebalances:[{...fill,positions:[],cash:1}],detail_stride:1});
  assert.match(await dashboard.innerText(),/No holdings or trades/);
  const flat=[10000,10000,10000];
  await show({days:data.days,wealth:{strategy:flat,reset:flat,hold:flat}});
  await button("Drawdown").click();
  assert.equal(await trades.count(),0);
  assert.equal(await dashboard.locator("svg polyline").count(),3);
  assert.doesNotMatch(await dashboard.innerHTML(),/NaN|Infinity/);
  assert.deepEqual(errors,[]);
  await audit(page);
  await page.close();
  console.log("Passed archive dashboard",width,colorScheme);
}

(async()=>{
  const browser=await chromium.launch({channel:"chrome"});
  try{
    for(const width of [1360,390,320])for(const theme of ["light","dark"])await run(browser,width,theme);
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
