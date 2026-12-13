"use strict";
// Standalone audit browser check. Use only the invented report from the Python tests.
const assert = require("node:assert/strict");
const {execFileSync} = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const {pathToFileURL} = require("node:url");
const {chromium} = require("playwright");

async function check(browser, url, width) {
  const isMobile = width < 700;
  const page = await browser.newPage({offline:true, viewport:{width,height:850}, hasTouch:isMobile, isMobile});
  const failures = [];
  page.on("pageerror", err => failures.push(err.message));
  page.on("request", request => { if (request.url() !== url) failures.push(request.url()); });
  await page.goto(url);
  const activate = selector => isMobile ? page.tap(selector) : page.click(selector);
  async function layout() {
    assert.deepEqual(await page.evaluate(width => {
      const bad = [];
      if (document.documentElement.scrollWidth > width || window.innerWidth > width) bad.push("page width");
      for (const el of document.querySelectorAll(".fund>*, .detail dd, .detail li, .metric")) {
        if (el.getClientRects().length && el.scrollWidth > el.clientWidth + 1) bad.push(el.outerHTML.slice(0, 120));
      }
      return bad;
    }, width), []);
  }
  const visible = () => page.locator("#rows a:visible strong").allTextContents();
  assert.deepEqual((await visible()).slice(0,2), ["GLD","SPY"]);
  await layout();
  await activate(".scope summary");
  assert.ok(await page.getByText("Missing paired data").isVisible());
  assert.ok(await page.getByText("Review volume").isVisible());
  await layout();
  await activate(".scope summary");
  await activate('#rows [href="#TLT"]');
  assert.ok(await page.isVisible("#TLT"));
  assert.equal(await page.locator("#TLT dd").nth(4).textContent(), "—");
  if (isMobile) {
    assert.equal(await page.evaluate(() => document.activeElement.id), "TLT");
    await activate("#TLT .back");
    assert.equal(await page.evaluate(() => document.activeElement.hash), "#TLT");
  }
  await page.selectOption("#filter", "partial");
  assert.deepEqual(await visible(), ["GLD","TLT"]);
  await page.selectOption("#order", "coverage");
  assert.deepEqual(await visible(), ["TLT","GLD"]);
  await page.selectOption("#filter", "pilot");
  assert.deepEqual(await visible(), ["BIL","IEF","SPY"]);
  assert.ok(await page.isVisible("#BIL"));
  await page.locator('[href="#IEF"]').press("Enter");
  assert.equal(await page.locator("#IEF dd").nth(3).textContent(), "0 / 4");
  assert.ok(await page.getByText("+1.83 bp", {exact:true}).isVisible());
  await layout();
  await activate("#theme");
  assert.ok(!await page.evaluate(() => document.documentElement.classList.contains("dark")));
  await page.selectOption("#filter", "cash");
  assert.deepEqual(await visible(), ["SPY"]);
  assert.ok(await page.isVisible("#SPY"));
  assert.match(await page.locator("#cards").textContent(), /50 expected rows/);
  await activate("#SPY summary");
  await layout();
  assert.deepEqual(failures, []);
  await page.close();
}

async function run() {
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), "audit-test-"));
  let browser;
  try {
    const file = path.join(folder,"audit.html");
    const html = execFileSync(process.env.QUANTLAB_TEST_PYTHON || "python", ["-B","-c",
      "import sys; sys.path.insert(0,'tests'); from test_history_audit_dashboard import synthetic_report, render_history_audit; print(render_history_audit(synthetic_report()))"]);
    fs.writeFileSync(file, html, {mode:0o600});
    browser = await chromium.launch({channel:"chrome", headless:true, args:["--disable-background-networking"]});
    for (const width of [1360,1024,390,320]) {
      await check(browser, pathToFileURL(file).href, width);
      console.log("Passed audit dashboard at", width, "px");
    }
  } finally {
    await browser?.close();
    fs.rmSync(folder,{recursive:true,force:true});
  }
}

run().catch(err => { console.error(err); process.exitCode = 1; });
