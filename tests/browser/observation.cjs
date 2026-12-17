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
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "quantlab-paper-"));
  let browser;
  try {
    const result = JSON.parse(execFileSync(process.env.QUANTLAB_TEST_PYTHON || "python3.13",
      ["-B","-m","quantlab","explore","observation","rehearse","--rule","momentum","--out",root],
      {encoding:"utf8",env:{...process.env,QL_HOME:path.join(root,"empty")}}));
    assert.equal(result.trading_enabled,false);
    browser = await chromium.launch({channel:"chrome",headless:true,args:["--disable-background-networking"]});
    for (const width of [1360,390,320]) for(const colorScheme of ["light","dark"]) {
      const mobile = width < 600;
      const page = await browser.newPage({offline:true,viewport:{width,height:900},colorScheme,
        hasTouch:mobile,isMobile:mobile});
      const errors = [];
      page.on("pageerror",e=>errors.push(e.message));
      page.on("request",r=>{if(!r.url().startsWith("file:")) errors.push(r.url());});
      await page.goto(pathToFileURL(result.results).href);
      assert.match(await page.locator("header").innerText(),/Synthetic only/);
      assert.equal(await page.locator("section > .metrics tbody tr").count(),18);
      assert.match(await page.locator("#revision .takeaway").innerText(),/2025-02-03.*2024-12-31/);
      assert.match(await page.locator("#outage .takeaway").innerText(),/Pending fill on 2025-03-03/);
      assert.match(await page.locator("#routine details").first().textContent(),/252-session return/);
      assert.equal(await page.locator("#routine td:text-is('FILLED')").count(),6);
      assert.equal(await page.locator("#revision td:text-is('MISSED')").count(),1);
      assert.equal(await page.locator("#revision td:text-is('PAUSED')").count(),2);
      assert.equal(await page.locator("#outage td:text-is('PENDING')").count(),1);
      const visible = await page.locator("#routine > .metrics").evaluate(box =>
        box.querySelector("tbody td:nth-child(4)").getBoundingClientRect().right <= box.getBoundingClientRect().right);
      assert.ok(visible,"Simulated fill status should be visible without scrolling");
      await audit(page);
      for (const locator of [page.getByRole("link",{name:"Missing fill price"}),
          ...await page.locator("#outage summary").all()]) {
        if (mobile) await locator.tap(); else await locator.click();
      }
      assert.match(await page.locator("#outage").innerText(),/Waiting for 2025-03-03/);
      assert.equal(await page.locator("#outage details tbody tr").count(),39);
      await audit(page);
      assert.deepEqual(errors,[]);
      await page.close();
      console.log("Passed paper rehearsal",width,colorScheme);
    }
  } finally {
    if (browser) await browser.close();
    fs.rmSync(root,{recursive:true,force:true});
  }
}
main().catch(e=>{console.error(e);process.exitCode=1;});
