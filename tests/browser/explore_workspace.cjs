"use strict";
const assert = require("node:assert/strict");
const {execFileSync} = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const {pathToFileURL} = require("node:url");
const {chromium} = require("playwright");
const {audit} = require("./run.cjs");

async function main(){
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), "quantlab-comparison-"));
  let browser;
  try {
    execFileSync(process.env.QUANTLAB_TEST_PYTHON || "python3.13",
      ["-B", path.resolve(__dirname, "../test_explore_workspace.py"), temp],
      {env:{...process.env, QL_HOME:path.join(temp,"empty")}});
    execFileSync(process.env.QUANTLAB_TEST_PYTHON || "python3.13",
      ["-B", path.resolve(__dirname, "../test_explore_report.py"), temp],
      {env:{...process.env, QL_HOME:path.join(temp,"empty")}});
    browser=await chromium.launch({channel:"chrome", headless:true, args:["--disable-background-networking"]});
    for (const width of [1360,390,320]) for (const colorScheme of ["light","dark"]){
      const mobile=width<600, errors=[];
      const page=await browser.newPage({offline:true, viewport:{width,height:870},colorScheme,
        hasTouch:mobile,isMobile:mobile});
      page.setDefaultTimeout(5000);
      page.on("pageerror",e=>errors.push(e.message));
      page.on("request",r=>{if(!r.url().startsWith("file:"))errors.push(r.url())});
      const open = name=>page.goto(pathToFileURL(path.join(temp,name+".html")).href);
      await open("run");
      await page.waitForSelector("#plot path");
      assert.equal(await page.locator("time").innerText(),"2025-04-02");
      assert.equal(await page.locator("#hold").textContent(),"$9,995.00");
      for(const [i,expected] of ["$9,995.00","-0.05%","99.95%","$5.00"].entries()){
        const button=page.getByRole("button").nth(i);
        if(mobile) await button.tap(); else await button.click();
        assert.equal(await button.getAttribute("aria-pressed"),"true");
        assert.equal(await page.locator("#reset").textContent(),expected);
        await audit(page);
      }
      const slider=page.getByRole("slider");
      const low=page.getByRole("button",{name:"Quarterly drawdown low on 2025-03-31"});
      if(mobile) await low.tap(); else await low.press("Enter");
      assert.equal(await page.getByRole("button",{name:"Drawdown",exact:true}).getAttribute("aria-pressed"),"true");
      assert.equal(await page.locator("#reset").textContent(),"-0.05%");
      assert.equal(await page.locator("#trade").innerText(),"Entry per portfolio · $9,995.00 traded · $5.00 cost");
      assert.equal(await slider.evaluate(el=>document.activeElement===el),true);
      await audit(page);
      await slider.press("Home");
      assert.equal(await page.locator("time").innerText(),"2025-03-31");
      await slider.press("ArrowRight");
      assert.equal(await page.locator("time").innerText(),"2025-04-01");
      assert.match(await slider.getAttribute("aria-valuetext"), /Quarterly reset/);
      await slider.press("End");
      assert.equal(await page.locator("#trade").innerText(),"No trades at this close");
      await page.locator("summary").click();
      await audit(page);
      await open("check");
      assert.match(await page.locator("main").innerText(),/No score/);
      assert.match(await page.locator("main").innerText(),/2025-04-01/);
      assert.equal(await page.locator("table,#paths,#plot").count(),0);
      await audit(page);
      await open("readiness");
      assert.match(await page.locator(".feed.warning").innerText(), /Provider stop/);
      assert.equal(await page.locator(".check").count(), 6);
      assert.equal(await page.locator(".blocked").count(), 1);
      assert.equal(await page.locator("table,.result").count(), 0);
      await page.locator("details").evaluateAll(nodes => nodes.forEach(node => node.open = true));
      await audit(page);
      await open("studies");
      assert.equal(await page.locator(".overview tbody tr").count(), 2);
      assert.equal(await page.locator(".result").count(), 1);
      await page.locator(".overview a").click();
      assert.ok(page.url().endsWith("#gold"));
      assert.match(await page.locator("#gold").innerText(), /Largest shortfall/);
      assert.match(await page.locator("#gold").innerText(), /−5.75 pp/);
      await audit(page);
      assert.deepEqual(errors,[]);
      await page.close();
      console.log("Passed exploratory workspace",width,colorScheme);
    }
  } finally {
    if (browser) await browser.close();
    fs.rmSync(temp,{recursive:true,force:true});
  }
}
main().catch(e=>{console.error(e);process.exitCode=1;});
