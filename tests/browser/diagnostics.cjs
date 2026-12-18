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
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), "quantlab-diagnostics-"));
  let browser;
  try {
    execFileSync(process.env.QUANTLAB_TEST_PYTHON || "python3.13",
      ["-B", path.resolve(__dirname,"../test_explore_diagnostics.py"), path.join(temp,"diagnostics.html")],
      {env:{...process.env, QL_HOME:path.join(temp,"empty")}});
    browser = await chromium.launch({channel:"chrome", headless:true, args:["--disable-background-networking"]});
    for (const width of [1360,390,320]) for (const colorScheme of ["light","dark"]) {
      const mobile = width < 600, errors = [];
      const page = await browser.newPage({offline:true, viewport:{width,height:870}, colorScheme,
        hasTouch:mobile, isMobile:mobile});
      page.setDefaultTimeout(5000);
      page.on("pageerror", e=>errors.push(e.message));
      page.on("request", r=>{ if (!r.url().startsWith("file:")) errors.push(r.url()); });
      await page.goto(pathToFileURL(path.join(temp,"diagnostics.html")).href);
      assert.equal(await page.locator(".year").count(),18);
      assert.match(await page.locator("h1").innerText(), /few months/);
      for (const row of await page.locator(".counts").allTextContents()) {
        assert.match(row, /wins · .*ties · .*losses/);
        assert.equal(row.match(/\d+/g).map(Number).reduce((a,b)=>a+b),108);
      }
      assert.equal(await page.locator(".counts").count(),2);
      assert.equal(await page.locator(".omitted").count(),2);
      assert.equal(await page.getByRole("columnheader",{name:"Includes zero"}).count(),1);
      await audit(page);
      for(const item of await page.locator("summary").all()) {
        if(mobile) await item.tap(); else await item.click();
      }
      const table = title => page.getByRole("region",{name:title,exact:true});
      for(const fee of [5,15]) {
        assert.equal(await table("Attribution at "+fee+" bp").locator("tbody tr").count(),10);
        assert.equal(await table("Drawdowns at "+fee+" bp").locator("tbody tr").count(),2);
        assert.equal(await table("Months at "+fee+" bp").locator("tbody tr").count(),108);
      }
      assert.equal(await table("Relative growth").locator("tbody tr").count(),4);
      assert.equal(await table("Paired resampling").locator("tbody tr").count(),9);
      assert.match(await page.locator("main").innerText(),/after seeing P22/);
      assert.equal(await page.locator("img").count(),0);
      await audit(page);
      assert.deepEqual(errors,[]);
      await page.close();
      console.log("Passed diagnostics report",width,colorScheme);
    }
  } finally {
    if (browser) await browser.close();
    fs.rmSync(temp,{recursive:true,force:true});
  }
}
main().catch(e=>{console.error(e);process.exitCode=1;});
