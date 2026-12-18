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
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), "quantlab-multi-"));
  let browser;
  try {
    execFileSync(process.env.QUANTLAB_TEST_PYTHON || "python3.13",
      ["-B", path.resolve(__dirname,"../test_explore_multi.py"), path.join(temp,"multi.html")],
      {env:{...process.env, QL_HOME:path.join(temp,"empty")}});
    browser = await chromium.launch({channel:"chrome", headless:true, args:["--disable-background-networking"]});
    for (const width of [1360,390,320]) for (const colorScheme of ["light","dark"]) {
      const mobile = width < 600, errors = [];
      const page = await browser.newPage({offline:true, viewport:{width,height:870}, colorScheme,
        hasTouch:mobile, isMobile:mobile});
      page.setDefaultTimeout(5000);
      page.on("pageerror", e=>errors.push(e.message));
      page.on("request", r=>{ if (!r.url().startsWith("file:")) errors.push(r.url()); });
      await page.goto(pathToFileURL(path.join(temp,"multi.html")).href);
      assert.match(await page.locator("h1").innerText(), /diversification/);
      const table = title => page.getByRole("region",{name:title,exact:true});
      assert.equal(await table("Account results").locator("tbody tr").count(),5);
      assert.equal(await table("Target weights").locator("tbody tr").count(),12);
      assert.equal(await table("Stress and recovery").locator("tbody tr").count(),5);
      assert.ok((await page.locator("#line0").getAttribute("points")).split(" ").length > 1200);
      await audit(page);
      await page.locator("#control").selectOption("equal");
      assert.match(await page.locator("#difference").innerText(), /\$0.00 .*0.00 pp/);
      assert.match(await page.locator("#frequency").innerText(), /in 0 of 1257/);
      await page.locator("#control").selectOption("benchmark");
      const price = await table("Account results").innerText();
      await page.locator("#cost").selectOption("15");
      assert.notEqual(await table("Account results").innerText(),price);
      await page.locator("#method").selectOption("inverse");
      await page.locator("#control").selectOption("passive");
      assert.equal(await page.locator("#legendB").innerText(),"Hold 80/20");
      await page.locator("#method").selectOption("parity");
      assert.equal(await page.locator("#legendA").innerText(),"Risk parity");
      await page.locator("#month").press("End");
      assert.match(await page.locator("#dates").innerText(),/2025-12-01/);
      await page.locator("#period").press("Home");
      assert.match(await page.locator("#reading").innerText(),/^2020-/);
      const shares=await page.locator("#targets tr td:last-child").allTextContents();
      assert.equal(shares.filter(v=>v==='9.09%').length,11);
      await page.locator("summary").click();
      assert.equal(await page.locator("dl dd").count(),14);
      assert.equal(await page.locator("img").count(),0);
      await audit(page);
      assert.deepEqual(errors,[]);
      await page.close();
      console.log("Passed multi report",width,colorScheme);
    }
  } finally {
    if (browser) await browser.close();
    fs.rmSync(temp,{recursive:true,force:true});
  }
}
main().catch(e=>{console.error(e);process.exitCode=1;});
