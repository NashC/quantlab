"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const {chromium} = require("playwright");
const {audit} = require("./run.cjs");

const base = "http://127.0.0.1:43220";
const codes = ["QQQ","BIL","SPY","EFA","AGG","XLK","XLU","XLE","SLV","GLD","XLF","TLT","TIP","IEF","YYY"];
const instruments = codes.map(code=>({
  code, name:"Sample "+code, first_close:"2010-02-01", last_close:"2025-12-31",
  venue:"ARCA", currency:"USD", reasons:code==="EFA" ? ["missing_sessions"] : []
}));
const source = ext=>fs.readFileSync(path.resolve(__dirname,"../../src/quantlab/explore_studio."+ext),"utf8");
async function test(browser,width,colorScheme) {
  const page = await browser.newPage({viewport:{width,height:900},colorScheme,isMobile:width<600});
  page.setDefaultTimeout(6000);
  const errors = [];
  page.on("pageerror",e=>errors.push(e.message));
  await page.route("**/*",r=>{
    const url=r.request().url();
    if(url===base+"/")return r.fulfill({contentType:"text/html",body:source("html")});
    if(url===base+"/studio.css")return r.fulfill({contentType:"text/css",body:source("css")});
    if(url===base+"/studio.js")return r.fulfill({contentType:"text/javascript",body:source("js")});
    if(url===base+"/api/catalog")return r.fulfill({json:{catalog_id:"pin",instruments,saved:[]}});
    assert.equal(url,base+"/api/coverage");
    assert.equal(r.request().headers()["x-quantlab-catalog"],"pin");
    return r.fulfill({json:{instruments,examined:15,candidates:14,exclusion_counts:{missing_sessions:1}}});
  });
  const pick = code=>page.getByRole("button",{name:"Shortlist "+code,exact:true});
  const link = page.locator("#universe-open");
  await page.goto(base);
  await page.click("#coverage-box summary");
  await page.click("#coverage");
  await page.waitForSelector("#screen-results");
  assert.equal(await pick("BIL").count(),0);
  assert.equal(await pick("EFA").count(),0);
  assert.ok(await page.getByRole("button",{name:"Add for review screened EFA"}).isEnabled());
  await page.selectOption("#screen-reason","missing_sessions");
  assert.equal(await page.locator("#screen-list li").count(),1);
  assert.match(await page.innerText("#screen-list"),/missing sessions/);
  await page.selectOption("#screen-mode","pass");
  await pick("SPY").click();
  assert.equal(await link.getAttribute("href"),null);
  await page.fill("#screen-query","agg");
  await pick("AGG").click();
  assert.equal(await link.getAttribute("href"),"/rotation#funds=AGG,SPY");
  await page.fill("#screen-query","");
  await page.click("#screen-more");
  for (const code of ["QQQ","XLK","XLU","XLE","SLV","GLD","XLF","TLT","TIP"]) await pick(code).click();
  assert.ok(await pick("IEF").isDisabled());
  await audit(page);
  await page.getByRole("button",{name:"Remove AGG from shortlist"}).click();
  assert.ok(await pick("IEF").isEnabled());
  await page.click("#universe-clear");
  assert.ok(await link.isHidden());
  await pick("QQQ").click();
  await pick("SPY").click();
  await page.fill("#start","2016-01-04");
  assert.ok(await page.locator("#screen-results").isHidden());
  assert.equal(await link.getAttribute("href"),null);
  await page.click("#coverage");
  await page.waitForSelector("#screen-results");
  assert.equal(await page.locator("#universe-picks button").count(),0);
  assert.deepEqual(errors,[]);
  await page.close();
  console.log("Passed universe",width,colorScheme);
}
(async()=>{
  const browser=await chromium.launch({channel:"chrome",args:["--disable-background-networking"]});
  try {
    for(const width of [1360,390,320])for(const scheme of ["light","dark"])await test(browser,width,scheme);
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
