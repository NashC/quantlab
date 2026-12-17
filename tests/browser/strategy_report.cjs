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
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), "quantlab-strategy-"));
  let browser;
  try {
    execFileSync(process.env.QUANTLAB_TEST_PYTHON || "python3.13",
      ["-B", path.resolve(__dirname,"../test_strategy_report.py"), temp],
      {env:{...process.env, QL_HOME:path.join(temp,"empty")}});
    browser = await chromium.launch({channel:"chrome", headless:true, args:["--disable-background-networking"]});
    for (const width of [1360,390,320]) for (const colorScheme of ["light","dark"]) {
      const mobile = width < 600, errors = [];
      const page = await browser.newPage({offline:true, viewport:{width,height:870}, colorScheme,
        hasTouch:mobile, isMobile:mobile});
      page.setDefaultTimeout(5000);
      page.on("pageerror", e=>errors.push(e.message));
      page.on("request", r=>{ if (!r.url().startsWith("file:")) errors.push(r.url()); });
      await page.goto(pathToFileURL(path.join(temp,"strategy.html")).href);
      await page.waitForSelector("#plot path");
      const slider = page.getByRole("slider");
      assert.equal(await page.locator("#plot text").filter({hasText:/^2017$/}).count(), 1);
      assert.equal(await page.locator("time").innerText(), "2025-12-31");
      await slider.press("Home");
      assert.equal(await page.locator("time").innerText(), "2017-01-03");
      const expected = ["$9,995.00", "-0.05%", "99.95%", "$5.00", "0.00%"];
      for (const [i,value] of expected.entries()) {
        const button = page.getByRole("button").nth(i);
        if (mobile) await button.tap(); else await button.click();
        assert.equal(await button.getAttribute("aria-pressed"), "true");
        assert.equal(await page.locator("#strategy").textContent(), value);
      }
      assert.equal(await page.locator("#benchmark").textContent(), "80.00%");
      const fills = page.getByLabel("Inspect a fill");
      await fills.selectOption({label:"2019-01-02 · 0.00% SPY"});
      assert.match(await slider.getAttribute("aria-valuetext"), /2018-12-31/);
      await fills.selectOption({label:"2019-02-01 · 80.00% SPY"});
      assert.equal(await page.locator("time").innerText(), "2019-02-01");
      assert.match(await page.locator("#trade").innerText(), /2019-01-31 · 100.00%/);
      assert.equal(await page.locator("#strategy").textContent(), "80.00%");
      const trough = page.locator(".episodes button[aria-label^='Rule trough']");
      const deepest = await trough.innerText();
      await trough.click();
      assert.equal(await page.locator("time").innerText(), deepest);
      assert.equal(await page.getByRole("button",{name:"Drawdown",exact:true}).getAttribute("aria-pressed"),"true");
      await page.locator("summary").click();
      const measure = page.getByRole("combobox", {name:"Compare"});
      assert.match(await page.locator(".years").innerText(), /−80.08 pp/);
      for (const value of ["turnover","cost_usd","mean_spy_weight","max_drawdown","ending_wealth_usd","total_return"]) {
        await measure.selectOption(value);
        assert.equal(await page.locator(".years tbody:visible").getAttribute("id"), value);
        assert.equal(await page.locator(".years tbody:visible tr").count(), 9);
        await audit(page);
      }
      assert.deepEqual(errors, []);
      await page.close();
      console.log("Passed strategy report",width,colorScheme);
    }
  } finally {
    if (browser) await browser.close();
    fs.rmSync(temp,{recursive:true,force:true});
  }
}
main().catch(e=>{console.error(e);process.exitCode=1;});
