"use strict";
// The only network connection is to a disposable loopback server and synthetic DuckDB.
const assert = require("node:assert/strict");
const {once} = require("node:events");
const {spawn} = require("node:child_process");
const path = require("node:path");
const readline = require("node:readline");
const {chromium} = require("playwright");
const {audit} = require("./run.cjs");

async function test(browser, url, width, colorScheme) {
  const mobile = width < 600;
  const page = await browser.newPage({viewport:{width, height:900}, colorScheme, hasTouch:mobile, isMobile:mobile});
  const errors = [];
  page.setDefaultTimeout(20000);
  page.on("pageerror", e=>errors.push(e.message));
  await page.route("**/*", route=>{
    const target = route.request().url();
    if (target.startsWith(url+"/")) return route.continue();
    errors.push(target);
    return route.abort();
  });
  const at = id => page.locator("#"+id);
  const click = async el => {
    await el.evaluate(node=>node.scrollIntoView({block:"center"}));
    return mobile ? el.tap() : el.click();
  };
  const frame = page.frameLocator("#report");
  const weight = symbol => page.getByLabel(symbol+" portfolio weight (%)");
  await page.goto(url);
  await weight("QQQ").waitFor();
  await audit(page);
  await click(at("use-range"));
  await click(page.locator("#coverage-box summary"));
  await click(at("coverage"));
  await at("screen-results").waitFor();
  assert.match(await at("screen-status").innerText(), /candidates among/);
  await at("screen-mode").selectOption("fail");
  await at("screen-query").fill("GAP");
  assert.match(await at("screen-list").innerText(), /Excluded/);
  await audit(page);
  await at("screen-mode").selectOption("pass");
  assert.equal(await page.locator("#screen-list li").count(),0);
  await at("screen-query").fill("QQQ");
  assert.match(await at("screen-list").innerText(), /Candidate/);
  await click(at("eligibility"));
  await page.waitForFunction(()=>document.querySelector("#status").textContent.includes("Ready for"));
  await frame.locator("body").waitFor();
  assert.ok(await at("download").isHidden());
  await at("screen-mode").selectOption("");
  await at("screen-query").fill("GAP");
  await click(page.getByRole("button",{name:"Add for review screened GAP"}));
  await weight("GAP").fill("10");
  await weight("QQQ").fill("70");
  await click(at("eligibility"));
  await page.waitForFunction(()=>document.querySelector("#status").textContent.includes("Blocked"));
  await audit(page);
  await at("start").fill("2025-04-01");
  assert.ok(await at("screen-results").isHidden());
  assert.ok(await at("report").isHidden());
  assert.deepEqual(errors,[]);
  await page.close();
  console.log("Passed eligibility", width, colorScheme);
}

async function main() {
  const child = spawn(process.env.QUANTLAB_TEST_PYTHON || "python3.13",
    ["-B",path.resolve(__dirname,"../test_explore_studio.py")],{stdio:["pipe","pipe","inherit"]});
  const lines = readline.createInterface({input:child.stdout});
  const done = once(child,"exit");
  let browser;
  try {
    const [url] = await Promise.race([once(lines,"line"),done]);
    assert.match(url,/^http:\/\/127\.0\.0\.1:\d+$/);
    browser = await chromium.launch({channel:"chrome",headless:true,args:["--disable-background-networking"]});
    for (const width of [1360,390,320]) for (const scheme of ["light","dark"]) {
      await test(browser,url,width,scheme);
    }
  } finally {
    child.stdin.end();
    if (browser) await browser.close();
    const [code] = await done;
    assert.equal(code,0);
  }
}
main().catch(e=>{console.error(e);process.exitCode=1;});
