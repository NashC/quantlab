"use strict";
const assert = require("node:assert/strict");
const {execFileSync} = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const {pathToFileURL} = require("node:url");
const {chromium} = require("playwright");

async function test() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(),"etf-browser-"));
  let browser;
  try {
    const file = path.join(dir,"explorer.html");
    const python = process.env.QUANTLAB_MARKET_PYTHON ||
      path.join(os.homedir(),"Library/Application Support/QuantLab/MarketTools/venv/bin/python");
    fs.writeFileSync(file, execFileSync(python,["-B","-c","import test_explorer; print(test_explorer.page())"],
      {cwd:path.resolve(__dirname,"../../market")}));
    browser = await chromium.launch({channel:"chrome", headless:true});
    for (const width of [1360,320]) {
      const context = await browser.newContext({viewport:{width,height:850},offline:true,hasTouch:width<600});
      const page = await context.newPage();
      const errors = [];
      page.on("pageerror",err => errors.push(err.message));
      page.on("request",r => { if (!r.url().startsWith("file:")) errors.push(r.url()); });
      await page.goto(pathToFileURL(file).href);
      const el = selector => page.locator(selector);
      assert.equal(await el("#ticker").textContent(),"AAA.US");
      assert.equal(await el("#chart path").count(),2);
      assert.equal((await el("#chart path").first().getAttribute("d")).split("M").length,3);
      assert.equal(await el("img").count(),0);
      await el("#review summary").click();
      assert.match(await el("#issues").innerText(),/<img src=bad>/);
      await el("article details:last-child summary").click();
      assert.match(await el("#comparisons").innerText(),/2024-04-02/);
      assert.match(await el("#comparisons").innerText(),/2024-04-05/);
      assert.match(await el("#comparisons").innerText(),/No overlap/);
      await el("#cursor").press("Home");
      assert.match(await el("#quote").innerText(),/Raw 90/);
      await el("#next").click();
      assert.match(await el("#page").innerText(),/13–17/);
      for(const [kind,value] of [["cash","0.25"],["splits","2/1"],["flags","return gap"],["gaps","2024-04-03"]]){
        await el("#kind").selectOption(kind);
        assert.ok((await el("#records").innerText()).includes(value));
        if (kind === "cash") assert.match(await el("#records").innerText(),/0\.125/);
      }
      await el("#start").fill("2024-04-03");
      await el("#end").fill("2024-04-03");
      assert.ok(await el("#plot").isHidden());
      assert.match(await el("#summary").innerText(),/No prices/);
      await el("#start").fill("2024-04-06");
      assert.match(await el("#summary").innerText(),/ordered/);
      assert.equal(await el("#records tbody tr").count(),0);
      await el("#reset").click();
      await el("#search").fill("xyz");
      assert.ok(await el("#fund").isHidden());
      await el("#search").fill("bb");
      assert.equal(await el("#ticker").innerText(),"BBB.US");
      assert.ok(await el("#comparisons").isHidden());
      assert.match(await el("#quote").innerText(),/Raw 1 /);
      await el("#search").fill("");
      await el("#filter").selectOption("gaps");
      assert.equal(await el("#list button").count(),1);
      assert.ok(await page.evaluate(w=>document.documentElement.scrollWidth<=w,width));
      assert.deepEqual(errors,[]);
      await context.close();
      console.log("ETF explorer passed at "+width+"px");
    }
  } finally {
    if (browser) await browser.close();
    fs.rmSync(dir,{recursive:true,force:true});
  }
}
test().catch(e=>{console.error(e);process.exitCode=1;});
