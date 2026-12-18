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
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), "quantlab-annual-"));
  let browser;
  try {
    execFileSync(process.env.QUANTLAB_TEST_PYTHON || "python3.13",
      ["-B", path.resolve(__dirname,"../test_explore_annual.py"), path.join(temp,"annual.html")],
      {env:{...process.env, QL_HOME:path.join(temp,"empty")}});
    browser = await chromium.launch({channel:"chrome", headless:true, args:["--disable-background-networking"]});
    for (const width of [1360,390,320]) for (const colorScheme of ["light","dark"]) {
      const mobile = width < 600, errors = [];
      const page = await browser.newPage({offline:true, viewport:{width,height:870}, colorScheme,
        hasTouch:mobile, isMobile:mobile});
      page.setDefaultTimeout(5000);
      page.on("pageerror", e=>errors.push(e.message));
      page.on("request", r=>{ if (!r.url().startsWith("file:")) errors.push(r.url()); });
      await page.goto(pathToFileURL(path.join(temp,"annual.html")).href);
      assert.match(await page.locator("h1").innerText(), /January/);
      const table = title => page.getByRole("region",{name:title,exact:true});
      assert.equal(await table("Comparison summary").locator("tbody tr").count(),8);
      const updates = table("Annual updates").locator("tbody tr");
      assert.equal(await updates.count(),8);
      for (const row of await updates.all()) {
        const values = await row.locator("td").allTextContents();
        assert.equal(values.length,7);
        assert.ok(Number(values[0]) <= 5 && Number(values[5])+Number(values[6]) <= 5);
      }
      assert.equal(await table("January weights").locator("tbody td").count(),24);
      await audit(page);
      for(const item of await page.locator("summary").all()) {
        if(mobile) await item.tap(); else await item.click();
      }
      for(const symbol of ["SPY","QQQ","GLD","EFA"]) {
        assert.equal(await table(symbol+" choices").locator("tbody tr").count(),6);
        for(const cost of [5,15]) {
          const name = symbol+" · "+cost+" bp ";
          assert.equal(await table(name+"accounts").locator("tbody tr").count(),4);
          assert.equal(await table(name+"years").locator("tbody tr").count(),6);
        }
      }
      assert.equal(await page.locator("dl dd").count(),36);
      assert.equal(await page.locator("img").count(),0);
      await audit(page);
      assert.deepEqual(errors,[]);
      await page.close();
      console.log("Passed annual report",width,colorScheme);
    }
  } finally {
    if (browser) await browser.close();
    fs.rmSync(temp,{recursive:true,force:true});
  }
}
main().catch(e=>{console.error(e);process.exitCode=1;});
