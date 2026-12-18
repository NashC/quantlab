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
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), "quantlab-forecast-"));
  let browser;
  try {
    execFileSync(process.env.QUANTLAB_TEST_PYTHON || "python3.13",
      ["-B", path.resolve(__dirname,"../test_explore_forecast.py"), path.join(temp,"forecast.html")],
      {env:{...process.env, QL_HOME:path.join(temp,"empty")}});
    browser = await chromium.launch({channel:"chrome", headless:true, args:["--disable-background-networking"]});
    for (const width of [1360,390,320]) for (const colorScheme of ["light","dark"]) {
      const mobile = width < 600, errors = [];
      const page = await browser.newPage({offline:true, viewport:{width,height:870}, colorScheme,
        hasTouch:mobile, isMobile:mobile});
      page.setDefaultTimeout(5000);
      page.on("pageerror", e=>errors.push(e.message));
      page.on("request", r=>{ if (!r.url().startsWith("file:")) errors.push(r.url()); });
      await page.goto(pathToFileURL(path.join(temp,"forecast.html")).href);
      assert.equal(await page.locator("#years .year").count(),9);
      assert.equal(await page.locator(".cards strong").count(),3);
      assert.match(await page.locator("h1").innerText(), /recent data/);
      await audit(page);
      for(const item of await page.locator("summary").all()) {
        if(mobile) await item.tap(); else await item.click();
      }
      const table = title => page.getByRole("region",{name:title,exact:true});
      for(const fee of [5,15]) {
        assert.equal(await table("Trading at "+fee+" bp").locator("tbody tr").count(),3);
        assert.equal(await table("Calendar years at "+fee+" bp").locator("tbody tr").count(),27);
      }
      assert.equal(await table("Monthly forecasts").locator("tbody tr").count(),108);
      assert.match(await table("Monthly forecasts").locator("tbody tr").last().innerText(),/Incomplete/);
      assert.equal(await table("Accuracy by fill year").locator("tbody tr").count(),9);
      assert.equal(await table("Portfolio year omissions").locator("tbody tr").count(),9);
      assert.match(await page.locator("#sensitivity").innerText(),/Added after the study/);
      assert.equal(await page.locator("img").count(),0);
      await audit(page);
      assert.deepEqual(errors,[]);
      await page.close();
      console.log("Passed forecast report",width,colorScheme);
    }
  } finally {
    if (browser) await browser.close();
    fs.rmSync(temp,{recursive:true,force:true});
  }
}
main().catch(e=>{console.error(e);process.exitCode=1;});
