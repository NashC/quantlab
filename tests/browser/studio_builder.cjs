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
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), "quantlab-builder-"));
  let browser;
  try {
    fs.writeFileSync(path.join(temp,"builder.html"), execFileSync(process.env.QUANTLAB_TEST_PYTHON || "python3.13",
      ["-IB", "-c", "from quantlab.studio_builder import render;print(render())"],
      {env:{...process.env, QL_HOME:path.join(temp,"empty")}}));
    browser = await chromium.launch({channel:"chrome", headless:true, args:["--disable-background-networking"]});
    for (const width of [1360,390,320]) for (const colorScheme of ["light","dark"]) {
      const mobile = width < 600, errors = [];
      const page = await browser.newPage({offline:true, viewport:{width,height:870}, colorScheme,
        hasTouch:mobile, isMobile:mobile});
      page.setDefaultTimeout(5000);
      page.on("pageerror", e=>errors.push(e.message));
      page.on("request", r=>{ if (!r.url().startsWith("file:")) errors.push(r.url()); });
      await page.goto(pathToFileURL(path.join(temp,"builder.html")).href);
      const target = page.locator('[name="cap_pct"]');
      await page.selectOption('[name="symbol"]',"EFA");
      await target.fill("74");
      const [item] = await Promise.all([page.waitForEvent("download"), page.getByText("Download strategy.json").click()]);
      assert.equal(item.suggestedFilename(),"strategy.json");
      const spec = JSON.parse(fs.readFileSync(await item.path(),"utf8"));
      assert.deepEqual(spec,{schema:1,symbol:"EFA",reserve:"BIL",signal:"momentum",lookback:252,
        cap_pct:74,fee_bp:5,rebalance:"monthly",fill:"next_close"});
      await target.fill("101");
      assert.equal(await target.evaluate(n=>n.validity.valid),false);
      const upload = data => page.setInputFiles("#file",{name:"strategy.json",mimeType:"application/json",
        buffer:Buffer.from(JSON.stringify(data))});
      await upload(spec);
      await page.getByText("Opened the saved rule.").waitFor();
      assert.equal(await target.inputValue(),"74");
      await upload({...spec,fee_bp:0.5,cap_pct:65});
      await page.getByText(/Unsupported strategy/).waitFor();
      assert.equal(await target.inputValue(),"74");
      await audit(page);
      assert.deepEqual(errors,[]);
      await page.close();
      console.log("Passed builder report",width,colorScheme);
    }
  } finally {
    if (browser) await browser.close();
    fs.rmSync(temp,{recursive:true,force:true});
  }
}
main().catch(e=>{console.error(e);process.exitCode=1;});
