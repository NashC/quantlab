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
  page.setDefaultTimeout(7000);
  page.on("pageerror", e=>errors.push(e.message));
  await page.route("**/*", route=>{
    const target = route.request().url();
    if (target.startsWith(url+"/")) return route.continue();
    errors.push(target);
    return route.abort();
  });
  const at = id => page.locator("#"+id);
  const click = el => mobile ? el.tap() : el.click();
  const frame = page.frameLocator("#report");
  const weight = symbol => page.getByLabel(symbol+" portfolio weight (%)");
  await page.goto(url);
  if (width === 1360 && colorScheme === "light") {
    const [editor] = await Promise.all([page.context().waitForEvent("page"),
      page.getByText("Configure and run a strategy").click()]);
    await editor.waitForLoadState();
    assert.equal(new URL(editor.url()).pathname, "/strategy-builder");
    await Promise.all([editor.waitForEvent("download", {timeout:5000}),
      editor.getByText("Download strategy.json").click()]);
    await editor.close();
    const rotation = await browser.newPage();
    await rotation.goto(url+"/rotation#funds=QQQ,SPY");
    assert.equal(await rotation.locator("#symbols").inputValue(),"QQQ, SPY");
    assert.equal(await rotation.locator("#top_n").inputValue(),"2");
    assert.ok(await rotation.locator("#run").isDisabled());
    await rotation.fill("#start_year","2024");
    await rotation.fill("#end_year","2022");
    assert.ok(await rotation.locator("#end_year:invalid").count());
    await rotation.fill("#end_year","2025");
    await rotation.fill("#start_year","2011");
    assert.equal(await rotation.locator("#end_year:invalid").count(),0);
    await rotation.selectOption("#mode","batch");
    assert.ok(await rotation.isDisabled("#frequency"));
    assert.ok(await rotation.isDisabled("#lookback"));
    await rotation.selectOption("#mode","single");
    assert.ok(await rotation.isEnabled("#frequency"));
    await rotation.close();
  }
  await weight("QQQ").waitFor();
  await audit(page);
  assert.match(await at("range-note").innerText(), /exceed/);
  await click(at("use-range"));
  assert.equal(await at("start").inputValue(),"2025-03-31");
  assert.equal(await at("through").inputValue(),"2025-04-02");
  assert.ok(await at("use-range").isHidden());
  await at("search").fill("PART");
  assert.match(await at("matches").innerText(),/Incomplete/);
  assert.equal(await page.locator("#weights .strategy-link").count(),1);
  assert.equal(await page.locator("#weights .strategy-link").getAttribute("href"),"/strategy-builder#symbol=QQQ");
  const [picked] = await Promise.all([page.context().waitForEvent("page"),
    click(at("matches").getByRole("link",{name:/Test strategy for PART /}))]);
  picked.setDefaultTimeout(9000);
  assert.equal(await picked.locator('[name="symbol"]').inputValue(),"PART");
  assert.ok(await picked.locator("#run").isDisabled());
  await picked.locator("#check").click();
  await picked.waitForFunction(()=>!document.querySelector("#check").disabled);
  assert.ok(await picked.locator("#run").isDisabled());
  assert.ok(await picked.locator("#report").isHidden());
  assert.ok(await picked.locator("#status").innerText());
  await audit(picked);
  await picked.close();
  await at("search").press("Escape");
  await click(page.locator("#coverage-box summary"));
  await click(at("coverage"));
  await at("screen-results").waitFor();
  assert.equal(await at("screen-list").getByRole("link",{name:/Test strategy for BIL /}).count(),0);
  assert.equal(await at("screen-list").getByRole("link",{name:/Test strategy for QQQ /}).getAttribute("href"),
               "/strategy-builder#symbol=QQQ");
  await audit(page);
  await click(page.locator("#coverage-box summary"));
  await at("portfolio").selectOption("annual");
  assert.match(await at("name").inputValue(),/Annual/);
  await at("name").fill("Quarter change with an extended portfolio name <example>");
  await at("portfolio").selectOption("monthly");
  await weight("QQQ").fill("60");
  await click(at("run"));
  assert.match(await at("status").innerText(), /100%/);
  assert.ok(await at("report").isHidden());
  await weight("BIL").fill("40");
  await click(at("run"));
  await frame.locator("#plot path").first().waitFor();
  const id = await at("saved").inputValue();
  assert.match(id,/^[a-f0-9]{64}$/);
  assert.equal(await frame.locator("h1").innerText(), "Quarter change with an extended portfolio name <example>");
  assert.equal(await frame.locator("#portfolio").innerText(),"$9,995.00");
  await click(frame.getByRole("button",{name:"Costs",exact:true}));
  assert.equal(await frame.locator("#benchmark").innerText(),"$5.00");
  assert.ok(await at("download").isVisible());
  await audit(page);
  await at("search").fill("GAP");
  if (mobile) await click(page.getByRole("button",{name:"Add GAP"}));
  else await at("search").press("Enter");
  assert.ok(await at("report").isHidden());
  await weight("GAP").fill("5");
  await weight("QQQ").fill("55");
  await click(at("run"));
  await frame.getByText("No score").waitFor();
  assert.equal(await frame.locator("#paths, #plot").count(),0);
  assert.match(await frame.locator("main").innerText(), /2025-04-01/);
  await at("saved").selectOption(id);
  assert.ok(await at("report").isHidden());
  assert.ok(await at("download").isHidden());
  await page.reload();
  await page.locator('#saved option[value="'+id+'"]').waitFor({state:"attached"});
  await at("saved").selectOption(id);
  await click(at("open"));
  await frame.locator("#plot path").first().waitFor();
  assert.match(await at("status").innerText(),/verified/i);
  assert.match(await at("status").innerText(),/responses at capture/);
  assert.equal(await weight("QQQ").inputValue(),"60");
  assert.equal(await at("portfolio").inputValue(),"monthly");
  assert.equal(await weight("GAP").count(),0);
  await audit(page);
  assert.deepEqual(errors,[]);
  await page.close();
  console.log("Passed interactive backtesting", width, colorScheme);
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
