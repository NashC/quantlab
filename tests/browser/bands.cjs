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
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), "quantlab-bands-"));
  let browser;
  try {
    execFileSync(process.env.QUANTLAB_TEST_PYTHON || "python3.13",
      ["-B", path.resolve(__dirname,"../test_explore_bands.py"), path.join(temp,"bands.html")],
      {env:{...process.env, QL_HOME:path.join(temp,"empty")}});
    browser = await chromium.launch({channel:"chrome", headless:true, args:["--disable-background-networking"]});
    for (const width of [1360,390,320]) for (const colorScheme of ["light","dark"]) {
      const mobile = width < 600, errors = [];
      const page = await browser.newPage({offline:true, viewport:{width,height:870}, colorScheme,
        hasTouch:mobile, isMobile:mobile});
      page.setDefaultTimeout(5000);
      page.on("pageerror", e=>errors.push(e.message));
      page.on("request", r=>{ if (!r.url().startsWith("file:")) errors.push(r.url()); });
      await page.goto(pathToFileURL(path.join(temp,"bands.html")).href);
      const count = name => page.getByRole("region",{name,exact:true}).locator("tbody tr").count();
      for (const key of [5,15,30]) assert.equal(await count("original "+key),7);
      assert.equal(await count("styles 5"),0);
      await audit(page);
      for (const el of await page.locator("summary").all()) await el.click();
      for (const key of [5,15,30]) assert.equal(await count("original "+key+" gaps"),3);
      await audit(page);
      for (const key of [5,15,30]) assert.equal(await count("original "+key+" timing"),6);
      assert.deepEqual(errors,[]);
      await page.close();
      console.log("Passed bands report",width,colorScheme);
    }
  } finally {
    if (browser) await browser.close();
    fs.rmSync(temp,{recursive:true,force:true});
  }
}
main().catch(e=>{console.error(e);process.exitCode=1;});
