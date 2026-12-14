"use strict";
// One private, server-free export per state. Exercise the same pages the CLI publishes.
const assert = require("node:assert/strict");
const {execFileSync} = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const {pathToFileURL} = require("node:url");
const {chromium} = require("playwright");
const {checkWorkspace} = require("./workspace.cjs");
const {checkDesigner} = require("./designer.cjs");
const {audit} = require("./run.cjs");

async function main() {
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), "quantlab-workspace-"));
  let browser;
  try {
    for (const mode of ["mixed", "complete", "review"]) {
      execFileSync(process.env.QUANTLAB_TEST_PYTHON || "python3.13",
        ["-I", "-B", "-m", "quantlab.workspace", "--demo", mode, "--out", path.join(temp, mode)],
        {env:{...process.env, QL_HOME:path.join(temp, "empty")}});
    }
    browser = await chromium.launch({channel:"chrome", headless:true, args:["--disable-background-networking"]});
    for (const width of [1360, 390, 320]) for (const colorScheme of ["light", "dark"]) {
      const mobile = width < 600, errors = [];
      const context = await browser.newContext({offline:true, viewport:{width, height:850},
        hasTouch:mobile, isMobile:mobile, colorScheme});
      const page = await context.newPage();
      page.setDefaultTimeout(6000);
      page.on("pageerror", e => errors.push(e.message));
      page.on("request", req => { if (!/^(file|blob):/.test(req.url())) errors.push(req.url()); });
      const open = (name, folder="mixed") => page.goto(pathToFileURL(path.join(temp, folder, name)).href);
      await checkWorkspace(page, open, audit, mobile);
      await checkDesigner(page, open, audit, mobile);
      for (const q of ["Q1","Q2"]) {
        await open("index.html","complete");
        await page.locator("#" + q).click();
        await page.locator('[data-page="' + q + '"]').click();
        assert.equal(await page.locator("tbody tr").count(), 8);
        assert.match(await page.locator("header").innerText(), /Synthetic rehearsal/);
        await page.locator("summary").click();
        assert.equal(await page.locator("details a").getAttribute("href"), q + ".json");
        await audit(page);
        if (mobile) {
          const scroll = page.locator(".scroll").first();
          assert.ok(await page.locator(".scroll-note").first().isVisible());
          assert.ok(await scroll.evaluate(node => {
            const weight = node.querySelector("tbody th");
            const before = weight.getBoundingClientRect().left;
            node.scrollLeft = node.scrollWidth;
            return node.scrollLeft > 0 && Math.abs(weight.getBoundingClientRect().left - before) < 1;
          }));
        }
        await page.locator("header a").click();
        assert.ok(page.url().endsWith("/index.html#" + q));
        await open(q + ".html","review");
        assert.match(await page.locator(".call").innerText(), q === "Q1" ? /No score/ : /Decision withheld/);
        assert.equal(await page.locator("tbody tr").count(), q === "Q1" ? 0 : 8);
        await audit(page);
      }
      assert.deepEqual(errors, []);
      console.log("Passed research workspace", width, colorScheme);
      await context.close();
    }
  } finally {
    if (browser) await browser.close();
    fs.rmSync(temp, {recursive:true, force:true});
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
