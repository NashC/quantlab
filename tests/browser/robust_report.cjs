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
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), "quantlab-robust-"));
  let browser;
  try {
    execFileSync(process.env.QUANTLAB_TEST_PYTHON || "python3.13",
      ["-B", path.resolve(__dirname,"../test_robust_report.py"), temp],
      {env:{...process.env, QL_HOME:path.join(temp,"empty")}});
    browser = await chromium.launch({channel:"chrome", headless:true, args:["--disable-background-networking"]});
    for (const width of [1360,390,320]) for (const colorScheme of ["light","dark"]) {
      const mobile = width < 600, errors = [];
      const page = await browser.newPage({offline:true, viewport:{width,height:870}, colorScheme,
        hasTouch:mobile, isMobile:mobile});
      page.setDefaultTimeout(5000);
      page.on("pageerror", e=>errors.push(e.message));
      page.on("request", r=>{ if (!r.url().startsWith("file:")) errors.push(r.url()); });
      await page.goto(pathToFileURL(path.join(temp,"robust.html")).href);
      const select = (name,value)=>page.getByRole("combobox",{name,exact:true}).selectOption(value);
      assert.equal(await page.locator("#cards article").count(),6);
      assert.equal(await page.locator("#cases tbody tr").count(),7);
      assert.equal(await page.locator("#years tbody tr").count(),9);
      assert.equal(await page.locator("#stress tbody tr").count(),2);
      assert.match(await page.locator("#stress").innerText(),/−2.01 pp/);
      await audit(page);
      await select("Scenario","medium");
      await select("Control","matched");
      await select("Rule","volatility");
      assert.match(await page.locator("#selection").innerText(), /Volatility targeting · Base vs Matched/);
      assert.equal(await page.locator("#scenario-hash").textContent(),"a".repeat(64));
      assert.equal(await page.locator("#diagnostic.active").count(),1);
      await select("Scenario","long");
      await select("Chart metric","max_drawdown");
      assert.match(await page.locator("#years").innerText(),/\+5.00 pp/);
      await select("Scenario","combined");
      assert.equal(await page.locator("#scenario-note img").count(),0);
      assert.equal(await page.locator("#scenario-hash").textContent(),"e".repeat(64));
      const details = page.locator("summary");
      if(mobile) await details.tap(); else await details.click();
      for(const id of ["passive","monthly","matched","lagged"]) {
        await select("Control",id);
        await select("Chart metric","ending_wealth_usd");
        assert.match(await page.locator("#cases").innerText(),/−\$1,889.13/);
        await audit(page);
      }
      await select("Control","base");
      await select("Scenario","cost");
      await select("Chart metric","cost_usd");
      await select("Rule","momentum");
      assert.equal(await page.locator("#control").inputValue(),"base");
      assert.equal(await page.locator("#cases tbody tr").count(),7);
      assert.equal(await page.locator("#cards b.negative").innerText(),"+$2.15");
      for(const table of ["years","stress","cases"]) {
        assert.match(await page.locator("#"+table).innerText(),/\+\$2\.15/);
      }
      await select("Scenario","base");
      assert.equal(await page.locator("#cards b.negative,#cards b.positive").count(),0);
      await audit(page);
      assert.deepEqual(errors,[]);
      await page.close();
      console.log("Passed robustness report",width,colorScheme);
    }
  } finally {
    if (browser) await browser.close();
    fs.rmSync(temp,{recursive:true,force:true});
  }
}
main().catch(e=>{console.error(e);process.exitCode=1;});
