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
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), "quantlab-dynamic-"));
  let browser;
  try {
    execFileSync(process.env.QUANTLAB_TEST_PYTHON || "python3.13",
      ["-B", path.resolve(__dirname,"../test_explore_dynamic.py"), path.join(temp,"dynamic.html")],
      {env:{...process.env, QL_HOME:path.join(temp,"empty")}});
    browser = await chromium.launch({channel:"chrome", headless:true, args:["--disable-background-networking"]});
    for (const width of [1360,390,320]) for (const colorScheme of ["light","dark"]) {
      const mobile = width < 600, errors = [];
      const page = await browser.newPage({offline:true, viewport:{width,height:870}, colorScheme,
        hasTouch:mobile, isMobile:mobile});
      page.setDefaultTimeout(5000);
      page.on("pageerror", e=>errors.push(e.message));
      page.on("request", r=>{ if (!r.url().startsWith("file:")) errors.push(r.url()); });
      await page.goto(pathToFileURL(path.join(temp,"dynamic.html")).href);
      assert.match(await page.locator("h1").innerText(), /allocation/);
      const table = title => page.getByRole("region",{name:title,exact:true});
      assert.equal(await table("Strategy results").locator("tbody tr").count(),11);
      assert.equal(await table("Stress returns").locator("tbody tr").count(),11);
      assert.equal(await table("Sensitivity").locator("tbody tr").count(),3);
      assert.equal(await page.locator(".year").count(),18);
      const row=table("Selected comparison").locator("tbody tr").first();
      const full=await row.innerText();
      await audit(page);
      await page.selectOption("#cost","15");
      assert.notEqual(full,await row.innerText());
      await page.selectOption("#model","relative_63");
      await page.selectOption("#base","equal");
      assert.match(await page.innerText("#caption"), /Relative · 63 minus Equal weight/);
      await page.selectOption("#model","equal");
      assert.deepEqual(await page.locator(".year span:last-child").allInnerTexts(),Array(18).fill("0.00 pp"));
      await page.selectOption("#model","volatility_63");
      assert.equal(await page.inputValue("#cost"),"15");
      await page.locator("summary").click();
      assert.equal(await page.locator("dl dd").count(),26);
      assert.equal(await page.locator("img").count(),0);
      await audit(page);
      assert.deepEqual(errors,[]);
      await page.close();
      console.log("Passed dynamic report",width,colorScheme);
    }
  } finally {
    if (browser) await browser.close();
    fs.rmSync(temp,{recursive:true,force:true});
  }
}
main().catch(e=>{console.error(e);process.exitCode=1;});
