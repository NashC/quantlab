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
  await click(page.locator("#batch summary"));
  const question = "Quarterly or monthly? <study> "+width+colorScheme;
  await at("question").fill(question);
  await at("name").fill("Quarterly");
  await click(at("batch-add"));
  assert.ok(await at("batch-run").isDisabled());
  await at("portfolio").selectOption("monthly");
  await at("name").fill("Monthly");
  await click(at("batch-add"));
  assert.equal(await page.locator("#variants li").count(),2);
  await audit(page);
  async function action(id, text) {
    const received = page.waitForResponse(r=>r.url().endsWith("/api/"+id),{timeout:20000});
    await click(at(id));
    await received;
    await page.waitForFunction(()=>!document.querySelector("#fields").disabled);
    assert.match(await at("status").innerText(), text);
    await frame.locator("body").waitFor();
  }
  await action("batch-preview",/Coverage preview/);
  assert.ok(await at("download").isHidden());
  await action("batch-run",/Batch saved/);
  assert.doesNotMatch(await at("status").innerText(),/Blocked/);
  const id = await at("batches").inputValue();
  assert.match(id,/^[a-f0-9]{64}$/);
  assert.match(await at("download").getAttribute("download"), /batch-.*html$/);
  await audit(page);
  await page.reload();
  await click(page.locator("#batch summary"));
  await page.locator('#batches option[value="'+id+'"]').waitFor({state:"attached"});
  await at("batches").selectOption(id);
  await action("batch-open",/Saved batch verified/);
  assert.equal(await at("question").inputValue(), question);
  await click(page.getByRole("button",{name:"Edit variant 2"}));
  assert.ok(await at("report").isHidden());
  assert.ok(await at("batch-run").isDisabled());
  assert.equal(await at("portfolio").inputValue(),"monthly");
  await at("name").fill("Annual");
  await at("portfolio").selectOption("annual");
  await click(at("batch-add"));
  await action("batch-run", /Batch saved/);
  assert.notEqual(await at("batches").inputValue(), id);
  await click(page.getByRole("button",{name:"Remove variant 1"}));
  assert.ok(await at("batch-run").isDisabled());
  assert.ok(await at("download").isHidden());
  await audit(page);
  assert.deepEqual(errors,[]);
  await page.close();
  console.log("Passed batch comparison", width, colorScheme);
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
