"use strict";
const assert = require("node:assert/strict");
const {execFileSync} = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const {pathToFileURL} = require("node:url");
const {chromium} = require("playwright");

async function check(browser, url, width) {
  const mobile = width <= 390;
  const page = await browser.newPage({offline:true, viewport:{width,height:850}, isMobile:mobile, hasTouch:mobile});
  const errors = [];
  page.on("request", req => {if (req.url() !== url) errors.push(req.url())});
  page.on("pageerror", err => errors.push(err.message));
  await page.goto(url);
  const activate = selector => mobile ? page.tap(selector) : page.click(selector);
  assert.ok(await page.locator(".raw").isVisible());
  assert.equal(await page.locator(".pilot article").count(), 3);
  await activate(".pilot article:first-child summary");
  assert.match(await page.locator(".pilot details[open]").innerText(), /ex-date/);
  await activate(".pilot article:last-child summary");
  assert.match(await page.locator(".pilot article:last-child details").innerText(), /per share/);
  await activate("#investigations > details summary");
  await activate("label[for=adjusted]");
  assert.ok(await page.locator(".adj").isVisible());
  assert.ok(await page.locator(".raw").isHidden());
  assert.ok(await page.locator(".adj").innerText().then(s => s.includes("SPY")));
  await activate("section:last-of-type details summary");
  for (const basis of ["price","adjusted"]) {
    await activate("label[for=" + basis + "]");
    assert.ok(await page.locator(".switch .asset:not(.labels):visible span:nth-child(7)").count() > 0);
    assert.deepEqual(await page.evaluate(() => [...document.querySelectorAll(
      "html, section, article, .asset, .asset span, .checks div, details[open]"
    )].filter(el => el.scrollWidth > el.clientWidth + 1).map(el => el.outerHTML.slice(0,100))), []);
  }
  assert.deepEqual(errors, []);
  await page.close();
}

async function operations(browser, folder) {
  const file = path.join(folder, "operations.html");
  const html = execFileSync(process.env.QUANTLAB_TEST_PYTHON || "python", ["-B", "-c",
    "import sys; sys.path.insert(0,'tests'); from test_operations_dashboard import sample,page; from test_command_center import flagged_delivery; print(page.render(*sample()[:3],flagged_delivery(),'a'*64))"]);
  fs.writeFileSync(file, html, {mode:0o600});
  for (const width of [1360, 390, 320]) {
    const mobile = width < 600;
    const view = await browser.newPage({offline:true, viewport:{width,height:850}, isMobile:mobile, hasTouch:mobile});
    const errors = [];
    const url = pathToFileURL(file).href;
    view.on("request", request => { if (request.url() !== url) errors.push(request.url()); });
    view.on("pageerror", error => errors.push(error.message));
    await view.goto(url);
    assert.equal(await view.locator("article").count(), 3);
    assert.equal(await view.locator("img,script").count(), 0);
    for (const selector of ["article:first-child summary", "tbody summary", "footer summary"]) {
      if (mobile) await view.tap(selector);
      else await view.locator(selector).press("Enter");
    }
    assert.equal(await view.locator("details[open]").count(), 3);
    const text = await view.locator("body").innerText();
    assert.match(text, /Local restore only · Verified/);
    assert.match(text, /Action review · IEF-div\.json/);
    assert.equal((text.match(/IEF-eod\.json/g) || []).length, 1);
    assert.ok(await view.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    assert.deepEqual(errors, []);
    await view.close();
    console.log("Passed research operations at", width, "px");
  }
}

async function run() {
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), "command-center-"));
  let browser;
  try {
    const file = path.join(folder, "view.html");
    const html = execFileSync(process.env.QUANTLAB_TEST_PYTHON || "python", ["-B", "-c",
      "import sys; sys.path.insert(0,'tests'); from test_command_center import fixture, render; print(render(**fixture()))"]);
    fs.writeFileSync(file, html, {mode:0o600});
    browser = await chromium.launch({channel:"chrome", headless:true, args:["--disable-background-networking"]});
    await operations(browser, folder);
    for (const width of [1360, 1024, 390, 320]) {
      await check(browser, pathToFileURL(file).href, width);
      console.log("Passed research command center at", width, "px");
    }
  } finally {
    await browser?.close();
    fs.rmSync(folder, {recursive:true, force:true});
  }
}

run().catch(err => { console.error(err); process.exitCode = 1; });
