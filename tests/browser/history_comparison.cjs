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
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), "quantlab-history-"));
  let browser;
  try {
    execFileSync(process.env.QUANTLAB_TEST_PYTHON || "python3.13",
      ["-B", path.resolve(__dirname,"../test_explore_history.py"), path.join(temp,"history.html")],
      {env:{...process.env, QL_HOME:path.join(temp,"empty")}});
    browser = await chromium.launch({channel:"chrome", headless:true, args:["--disable-background-networking"]});
    for (const width of [1360,390,320]) for (const colorScheme of ["light","dark"]) {
      const mobile = width < 600, errors = [];
      const page = await browser.newPage({offline:true, viewport:{width,height:870}, colorScheme,
        hasTouch:mobile, isMobile:mobile});
      page.setDefaultTimeout(5000);
      page.on("pageerror", e=>errors.push(e.message));
      page.on("request", r=>{ if (!r.url().startsWith("file:")) errors.push(r.url()); });
      await page.goto(pathToFileURL(path.join(temp,"history.html")).href);
      assert.match(await page.locator("h1").innerText(), /equity/);
      const table = title => page.getByRole("region",{name:title,exact:true});
      assert.equal(await table("Matched weights").locator("tbody tr").count(),5);
      assert.equal(await table("Full history").locator("tbody tr").count(),12);
      assert.equal(await table("Stress").locator("tbody tr").count(),12);
      assert.equal(await page.locator("#period option").count(),21);
      const row=table("Selected period").locator("tbody tr").first();
      const full=await row.innerText();
      await audit(page);
      await page.selectOption("#period","2008");
      assert.notEqual(full,await row.innerText());
      const entry=await row.innerText();
      await page.selectOption("#cost","15");
      assert.notEqual(entry,await row.innerText());
      assert.equal(await page.innerText("#heading"),"2008 · 15 bp");
      await page.selectOption("#period","2020–2025");
      assert.equal(await page.innerText("#heading"),"2020–2025 · 15 bp");
      assert.equal(await table("Selected period").locator("tbody tr").count(),12);
      await page.locator("summary").click();
      assert.equal(await page.locator("dl dd").count(),28);
      assert.equal(await page.locator("img").count(),0);
      await audit(page);
      assert.deepEqual(errors,[]);
      await page.close();
      console.log("Passed history report",width,colorScheme);
    }
  } finally {
    if (browser) await browser.close();
    fs.rmSync(temp,{recursive:true,force:true});
  }
}
main().catch(e=>{console.error(e);process.exitCode=1;});
