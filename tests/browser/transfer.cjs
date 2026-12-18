"use strict";
const assert = require("node:assert/strict");
const {execFileSync} = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const {pathToFileURL} = require("node:url");
const {chromium} = require("playwright");
const {audit} = require("./run.cjs");

async function main() {
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), "quantlab-transfer-"));
  let browser;
  try {
    execFileSync(process.env.QUANTLAB_TEST_PYTHON || "python3.13",
      ["-B", path.resolve(__dirname,"../test_explore_transfer.py"), path.join(temp,"transfer.html")],
      {env:{...process.env, QL_HOME:path.join(temp,"empty")}});
    browser = await chromium.launch({channel:"chrome", headless:true, args:["--disable-background-networking"]});
    for (const width of [1360,390,320]) for (const colorScheme of ["light","dark"]) {
      const mobile = width < 600, errors = [];
      const page = await browser.newPage({offline:true, viewport:{width,height:870}, colorScheme,
        hasTouch:mobile, isMobile:mobile});
      page.setDefaultTimeout(5000);
      page.on("pageerror", e=>errors.push(e.message));
      page.on("request", r=>{ if (!r.url().startsWith("file:")) errors.push(r.url()); });
      await page.goto(pathToFileURL(path.join(temp,"transfer.html")).href);
      assert.match(await page.locator("h1").innerText(), /across ETFs/);
      assert.equal(await page.locator(".cards section").count(),3);
      assert.deepEqual(await page.locator(".cards h2").allTextContents(),["QQQ","GLD","EFA"]);
      assert.match(await page.locator(".period").innerText(),/SPY replication verified/);
      const table = title => page.getByRole("region",{name:title,exact:true});
      assert.equal(await table("Matched results").locator("tbody tr").count(),4);
      assert.equal(await table("Passive comparison").locator("tbody tr").count(),4);
      assert.equal(await page.locator(".cards .reason").count(),3);
      for (const text of await page.locator(".cards .ranges").allTextContents()) {
        assert.match(text, /^[0-3] of 3 error ranges and [0-6] of 6 growth ranges include zero/);
      }
      await audit(page);
      for(const item of await page.locator("summary").all()) {
        if(mobile) await item.tap(); else await item.click();
      }
      for(const symbol of ["QQQ","GLD","EFA","SPY"]) {
        assert.equal(await table(symbol+" portfolios").locator("tbody tr").count(),6);
        assert.equal(await table(symbol+" sensitivity").locator("tbody tr").count(),2);
        assert.equal(await table(symbol+" forecast errors").locator("tbody tr").count(),9);
      }
      assert.equal(await table("Paired resampling").locator("tbody tr").count(),36);
      assert.equal(await page.locator("dl dd").count(),31);
      assert.equal(await page.locator("img").count(),0);
      await audit(page);
      assert.deepEqual(errors,[]);
      await page.close();
      console.log("Passed transfer report",width,colorScheme);
    }
  } finally {
    if (browser) await browser.close();
    fs.rmSync(temp,{recursive:true,force:true});
  }
}
main().catch(e=>{console.error(e);process.exitCode=1;});
