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
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), "quantlab-equity-"));
  let browser;
  try {
    execFileSync(process.env.QUANTLAB_TEST_PYTHON || "python3.13",
      ["-B", path.resolve(__dirname,"../test_explore_equity.py"), path.join(temp,"equity.html")],
      {env:{...process.env, QL_HOME:path.join(temp,"empty")}});
    browser = await chromium.launch({channel:"chrome", headless:true, args:["--disable-background-networking"]});
    for (const width of [1360,390,320]) for (const colorScheme of ["light","dark"]) {
      const mobile = width < 600, errors = [];
      const page = await browser.newPage({offline:true, viewport:{width,height:870}, colorScheme,
        hasTouch:mobile, isMobile:mobile});
      page.setDefaultTimeout(5000);
      page.on("pageerror", e=>errors.push(e.message));
      page.on("request", r=>{ if (!r.url().startsWith("file:")) errors.push(r.url()); });
      await page.goto(pathToFileURL(path.join(temp,"equity.html")).href);
      assert.match(await page.locator("h1").innerText(), /equity/);
      const table = title => page.getByRole("region",{name:title,exact:true});
      assert.equal(await table("Portfolio comparison").locator("tbody tr").count(),12);
      assert.equal(await table("Stress periods").locator("tbody tr").count(),12);
      const matched = table("Matched equity weights").locator("tbody tr");
      assert.equal(await matched.count(),5);
      assert.match(await matched.first().innerText(),/^40%/);
      assert.equal(await page.locator("#plot circle").count(),13);
      await audit(page);
      await page.locator("#model").selectOption("spy_80");
      assert.equal(await page.locator("#gap").innerText(),"$0.00");
      assert.equal(await page.locator("#up").innerText(),"100.00%");
      await page.locator("#model").selectOption("broad_60");
      assert.match(await page.locator("#allocation").innerText(), /VNQ 12.00%/);
      const wealth = await page.locator("#wealth").innerText();
      await page.locator("#cost").selectOption("15");
      assert.equal(await matched.count(),5);
      assert.match(await matched.last().innerText(),/^80%/);
      assert.notEqual(wealth,await page.locator("#wealth").innerText());
      assert.equal(await page.locator("#model").inputValue(),"broad_60");
      await page.locator("#plot circle").first().dispatchEvent("click");
      assert.equal(await page.locator("#model").inputValue(),"spy_40");
      await page.locator("summary").click();
      assert.equal(await page.locator("dl dd").count(),28);
      assert.equal(await page.locator("img").count(),0);
      await audit(page);
      assert.deepEqual(errors,[]);
      await page.close();
      console.log("Passed equity report",width,colorScheme);
    }
  } finally {
    if (browser) await browser.close();
    fs.rmSync(temp,{recursive:true,force:true});
  }
}
main().catch(e=>{console.error(e);process.exitCode=1;});
