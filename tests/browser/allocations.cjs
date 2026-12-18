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
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), "quantlab-allocations-"));
  let browser;
  try {
    execFileSync(process.env.QUANTLAB_TEST_PYTHON || "python3.13",
      ["-B", path.resolve(__dirname,"../test_explore_allocations.py"), path.join(temp,"allocations.html")],
      {env:{...process.env, QL_HOME:path.join(temp,"empty")}});
    browser = await chromium.launch({channel:"chrome", headless:true, args:["--disable-background-networking"]});
    for (const width of [1360,390,320]) for (const colorScheme of ["light","dark"]) {
      const mobile = width < 600, errors = [];
      const page = await browser.newPage({offline:true, viewport:{width,height:870}, colorScheme,
        hasTouch:mobile, isMobile:mobile});
      page.setDefaultTimeout(5000);
      page.on("pageerror", e=>errors.push(e.message));
      page.on("request", r=>{ if (!r.url().startsWith("file:")) errors.push(r.url()); });
      await page.goto(pathToFileURL(path.join(temp,"allocations.html")).href);
      assert.match(await page.locator("h1").innerText(), /fixed weight/);
      const table = title => page.getByRole("region",{name:title,exact:true});
      assert.equal(await table("Full period").locator("tbody tr").count(),4);
      assert.equal(await table("Three-year windows").locator("tbody tr").count(),8);
      assert.equal(await table("Three-year windows").locator("tbody td").count(),80);
      const outcomes = table("Full-period outcomes").locator("tbody tr");
      assert.equal(await outcomes.count(),8);
      for (const row of await outcomes.all()) {
        assert.equal((await row.locator("td").allTextContents()).reduce((n,x)=>n+Number(x),0),9);
      }
      assert.equal(await table("Same weight at both costs").locator("tbody tr").count(),4);
      await audit(page);
      for(const item of await page.locator("summary").all()) {
        if(mobile) await item.tap(); else await item.click();
      }
      for(const symbol of ["SPY","QQQ","GLD","EFA"]) for(const cost of [5,15]){
        const name = symbol+" · "+cost+" bp ";
        assert.equal(await table(name+"accounts").locator("tbody tr").count(),12);
        assert.equal(await table(name+"recoveries").locator("tbody tr").count(),12);
        assert.equal(await table(name+"outcomes").locator("tbody tr").count(),11);
        assert.equal(await table(name+"windows").locator("tbody tr").count(),73);
      }
      assert.equal(await page.locator("dl dd").count(),100);
      assert.equal(await page.locator("img").count(),0);
      await audit(page);
      assert.deepEqual(errors,[]);
      await page.close();
      console.log("Passed allocations report",width,colorScheme);
    }
  } finally {
    if (browser) await browser.close();
    fs.rmSync(temp,{recursive:true,force:true});
  }
}
main().catch(e=>{console.error(e);process.exitCode=1;});
