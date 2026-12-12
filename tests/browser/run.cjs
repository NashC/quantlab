"use strict";
// The browser, its profile, all pages and downloads are disposable. No server is started.
const assert = require("node:assert/strict");
const {execFileSync} = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const {pathToFileURL} = require("node:url");
const {chromium} = require("playwright");
const {accounting} = require("../fixtures/dashboard-hand.cjs");

async function audit(page) {
  // Check real accessible names, including icon-only controls and native form labels.
  for (const role of ["button", "combobox", "link", "slider"]) {
    const unnamed = page.getByRole(role, {name: "", exact: true});
    assert.deepEqual(await unnamed.evaluateAll(nodes => nodes.map(n => n.outerHTML.slice(0, 120))), []);
  }
  const issues = await page.evaluate(() => {
    const problems = [];
    const clipped = (mode, delta) => (mode === "clip" || mode === "hidden") && delta > 1;
    if (document.documentElement.scrollWidth > innerWidth) problems.push("page wider than viewport");
    for (const el of document.querySelectorAll("body *")) {
      if (el.closest("details:not([open]) > :not(summary)")) continue;
      if (!(el instanceof HTMLElement) || !el.getClientRects().length) continue;
      // Wide tables have their own horizontal scroll area. Hidden overflow is data loss.
      const style = getComputedStyle(el);
      if (clipped(style.overflowX, el.scrollWidth - el.clientWidth) ||
          clipped(style.overflowY, el.scrollHeight - el.clientHeight))
        problems.push("clipped " + el.outerHTML.slice(0, 80));
      if (el.matches("button:enabled,select:enabled,a[href],summary,[role=slider],input:enabled")) {
        if (!el.checkVisibility({opacityProperty:true, visibilityProperty:true}) ||
            !el.offsetWidth || !el.offsetHeight || style.pointerEvents === "none" ||
            el.closest("[inert],[aria-hidden=true]") || (el.tabIndex < 0 && !el.hasAttribute("data-bin")))
          problems.push("unreachable " + el.outerHTML.slice(0, 80));
      }
    }
    return problems;
  });
  assert.deepEqual(issues, [], page.url());
}

async function demo(page, activate) {
  const loc = s => page.locator(s);
  assert.equal(await loc("#stage").innerText(), "Synthetic demo");
  await loc("#theme").press("Tab");
  assert.ok(await loc("#help:focus").isVisible());
  await page.keyboard.press("Enter");
  await loc("#info").waitFor();
  await page.keyboard.press("Escape");
  await loc("#info").waitFor({state:"hidden"});
  assert.ok(await loc("#help:focus").isVisible());
  await activate("#brief summary");
  await audit(page);
  await activate("#ranges button:text-is('3Y')");
  const start = loc("#overviewNav [data-part=start]");
  const first = Number(await start.getAttribute("aria-valuenow"));
  assert.ok(first > 0);
  await start.press("ArrowRight");
  assert.equal(Number(await start.getAttribute("aria-valuenow")), first + 1);
  const range = await loc("#overviewNav output").innerText();
  await activate("#traceRange");
  assert.equal(await loc("#spanLabel").innerText(), range);
  await activate("#stack .lane:first-child svg");
  assert.ok(await loc("#release").isVisible());
  const close = await loc("#session").innerText();
  await activate("#fitWindow");
  assert.notEqual(await loc("#spanLabel").innerText(), range);
  assert.equal(await loc("#session").innerText(), close);
  await activate("#fitWindow");
  assert.equal(await loc("#spanLabel").innerText(), range);
  await loc("#stack").press("Escape");
  assert.ok(await loc("#release").isHidden());
  await audit(page);

  // Reconstruct every exported window from the downloaded closes, even
  // though the charts are zoomed to only three years.
  const daily = await csv(page, activate, "Daily wealth");
  await loc("#baseline").selectOption("2");
  const rolling = await csv(page, activate, "Rolling windows");
  let row = 0;
  for (const n of [252, 756, 1260]) {
    for (let end = n; end < daily.length; end++) {
      const r = rolling[row++];
      const start = daily[end-n], finish = daily[end];
      assert.equal(r.benchmark, "buy_hold_80_20");
      assert.equal(+r.sessions, n);
      assert.equal(r.start_close, start.session);
      assert.equal(r.end_close, finish.session);
      const annual = key => (finish[key] / start[key]) ** (252/n) - 1;
      near(r.strategy_annual_return, annual("trend"));
      near(r.benchmark_annual_return, annual("buy_hold_80_20"));
      near(r.annual_return_gap, annual("trend") - annual("buy_hold_80_20"));
    }
  }
  assert.equal(rolling.length, row);
  await activate("nav [href='#drawdowns']");
  await loc("#rankBy").selectOption("time");
  await audit(page);
  const recovery = "#spells [data-path='0'][data-spell='0']";
  const trough = (await loc(recovery + " small").innerText()).match(/^Trough (.+?) ·/)[1];
  await activate(recovery);
  await loc("#timeline").waitFor();
  assert.equal(await loc("#session").innerText(), trough);
  assert.ok(await loc("#release").isVisible());
  await activate("nav [href='#details']");
  await loc("#details").waitFor();
  assert.equal(await loc("#details dt:text-is('Research provider') + dd").innerText(), "Invented data");
  await audit(page);
}

async function csv(page, activate, label) {
  await activate("#export");
  const [download] = await Promise.all([
    page.waitForEvent("download"), activate("#downloads button:text-is('" + label + " · CSV')")
  ]);
  assert.match(download.suggestedFilename(), /^quantlab-synthetic-.*\.csv$/);
  // These exports contain only plain numbers, dates and identifiers.
  const text = fs.readFileSync(await download.path(), "utf8");
  const [keys, ...rows] = text.trimEnd().split(/\r?\n/).map(line => {
    assert.match(line, /^"[^"]*"(,"[^"]*")*$/);
    return line.slice(1,-1).split('","');
  });
  return rows.map(fields => {
    assert.equal(fields.length, keys.length);
    return Object.fromEntries(keys.map((key, i) => [key, fields[i]]));
  });
}

function near(actual, expected) {
  assert.ok(actual && Math.abs(Number(actual) - expected) < 1e-12, actual + " vs " + expected);
}

async function hand(page, activate) {
  const loc = s => page.locator(s);
  const {cards, losses, dates, trades, wealth, held} = accounting;
  assert.equal(await loc("#stage").innerText(), "Synthetic fixture");
  await activate("#dates");
  await loc("#dateFrom").fill("2026-12-22");
  assert.ok(await loc("#applyDates").isDisabled());
  await loc("#dateFrom").fill("2026-12-21");
  await activate("#applyDates");
  assert.equal(await loc("#legend b").first().innerText(), "+2.00%");
  await loc("#frequency").selectOption("21");
  assert.match(await loc("#returnBody").innerText(), /at least 22 closes/);
  await audit(page);
  for (const [id, key] of [[1,"spy"],[2,"mix"]]) {
    await loc("#baseline").selectOption(String(id));
    assert.deepEqual(await loc(".metric strong").allInnerTexts(), cards.map(c => c.value));
    assert.deepEqual(await loc(".metric small b").allInnerTexts(), cards.map(c => c[key]));
    await activate("#traceRange");
    await loc("#timeline").waitFor();
    await loc("#stack").press("Home");
    assert.equal(await loc("#session").innerText(), "Dec 21, 2026");
    assert.deepEqual(await loc("#stack .lane:nth-child(2) b").allInnerTexts(),
      [0,id].map(i => (losses[i][5]*100).toFixed(2) + "%"));
    assert.ok(await loc("#measure").isDisabled());
    await activate("nav [href='#overview']");
    await loc("#overview").waitFor();
  }

  // Downloads must retain all closes, both controls and sub-cent precision under zoom.
  const daily = await csv(page, activate, "Daily wealth");
  assert.deepEqual(daily.map(row => row.session), dates);
  assert.deepEqual(daily.map(row => row.holding), held);
  daily.forEach((row, i) => {
    assert.equal(row.stage, "Synthetic fixture");
    ["trend","buy_hold_spy","buy_hold_80_20"].forEach((key,p) => near(row[key], wealth[p][i]));
  });
  const decisions = await csv(page, activate, "All decisions");
  assert.equal(decisions.length, trades.length);
  await activate("nav [href='#ledger']");
  await loc("#ledger").waitFor();
  await audit(page);
  for (const [i, trade] of trades.entries()) {
    const row = decisions[i];
    assert.equal(row.session, trade.session);
    assert.equal(row.target, trade.target);
    for (const key of ["traded_usd","fees_usd","wealth_after_fees_usd"]) near(row[key], trade[key]);
    const label = "Dec " + trade.session.slice(-2) + ", 2026";
    await activate("#trades button:text-is('" + label + "')");
    assert.equal(await loc("#modalTitle").innerText(), label);
    assert.equal(await loc("#content dt:text-is('Fees') + dd").innerText(), "$" + trade.fees_usd.toFixed(4));
    if (i === 0) await page.keyboard.press("Escape");
    else {
      await activate("#traceFill");
      await loc("#timeline").waitFor();
      assert.equal(await loc("#session").innerText(), label);
      assert.match(await loc("#tradeInfo").innerText(), /SPY → BIL/);
    }
  }

  // The passive mix is still below its Dec 21 peak at the last mark.
  await activate("nav [href='#drawdowns']");
  const open = "#spells [data-path='1'][data-spell='0']";
  assert.match(await loc(open).innerText(), /Dec 21, 2026 → Open/);
  await activate(open);
  await loc("#timeline").waitFor();
  assert.equal(await loc("#session").innerText(), "Dec 22, 2026");
  assert.equal(await loc("#stack .lane:nth-child(2) b").last().innerText(), (losses[2][6]*100).toFixed(2) + "%");
}

async function pending(page, activate) {
  const loc = s => page.locator(s);
  assert.equal(await loc("#stage").innerText(), "Frozen historical");
  assert.match(await loc("#notice").innerText(), /Frozen screen pending replay/);
  assert.equal(await loc("#brief .tag").innerText(), "Pending replay");
  await activate("#brief summary");
  assert.match(await loc("#findings").innerText(), /needs a matching replay/);
  await activate("nav [href='#diagnostics']");
  await loc("#diagnostics").waitFor();
  assert.match(await loc("#diagnostics .summary").innerText(), /Pending replay\. No extension is authorized\./);
  await audit(page);
  await activate("nav [href='#details']");
  await loc("#details").waitFor();
  assert.equal(await loc("#details dt:text-is('Research provider') + dd").innerText(), "Unavailable");
  assert.equal(await loc("#details dt:text-is('Matching replay') + dd").innerText(), "None recorded");
}

async function health(page, activate, embedded, missing) {
  if (embedded) {
    await activate("#market-health > summary");
    assert.match(await page.locator("#research-source").innerText(),
      /Invented data · Jan 7, 2008 – Dec 31, 2015 · Snapshot [a-f0-9]{12}/);
  }
  const rows = page.locator("#mh-daily tbody tr");
  await rows.first().waitFor();
  const symbols = ["SPY","BIL","QQQ","IWM","EFA","EEM","TLT","IEF","GLD","VNQ"];
  assert.deepEqual((await rows.locator("td:first-child").allInnerTexts()).sort(), symbols.sort());
  for (const row of await rows.all()) {
    const [symbol, ...cells] = await row.locator("td").allInnerTexts();
    const scope = ["SPY","BIL"].includes(symbol) ? "Bars + dividends + splits" : "Bars only";
    assert.deepEqual(cells, missing ? Array(5).fill("Unavailable")
      : ["Current", "2026-12-14", scope, "Baseline", "None"], symbol);
  }
  await audit(page);
}

async function check(browser, folder, mobile, light) {
  const viewport = mobile ? {width:390, height:844} : {width:1360, height:900};
  const context = await browser.newContext({viewport, isMobile:mobile, hasTouch:mobile,
    offline:true, serviceWorkers:"block", acceptDownloads:true});
  const errors = [];
  context.on("request", request => {
    if (!request.url().startsWith(pathToFileURL(folder + path.sep).href) || !request.isNavigationRequest()) errors.push("Unexpected request " + request.url());
  });
  context.on("weberror", error => errors.push(String(error.error())));
  context.on("console", msg => { if (msg.type() === "error") errors.push(msg.text()); });
  const page = await context.newPage();
  page.setDefaultTimeout(5000);
  page.on("websocket", socket => errors.push("Unexpected socket " + socket.url()));
  const activate = selector => page.locator(selector)[mobile ? "tap" : "click"]();
  const open = async (name, themed=true) => {
    await page.goto(pathToFileURL(path.join(folder, name + ".html")).href);
    assert.deepEqual(errors, []);
    if (themed) {
      if (light) await activate("#theme");
      assert.equal(await page.locator("html").evaluate(el => getComputedStyle(el).colorScheme), light ? "light" : "dark");
    }
  };
  try {
    await open("demo");
    await demo(page, activate);
    await open("pending");
    await pending(page, activate);
    await open("hand");
    await hand(page, activate);
    for (const missing of [false, true]) {
      const prefix = missing ? "missing-" : "";
      await open(prefix + "dashboard");
      await health(page, activate, true, missing);
      if (!light) { // The standalone health page has no theme switch.
        await open(prefix + "health", false);
        await health(page, activate, false, missing);
      }
    }
    assert.deepEqual(errors, []);
    console.log("Passed", viewport.width, light ? "light" : "dark");
  } catch (error) {
    console.error(viewport.width, light ? "light" : "dark", page.url(), errors);
    throw error;
  } finally {
    await context.close();
  }
}

async function main() {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "quantlab-browser-"));
  let browser;
  try {
    const folder = path.join(tmp, "pages");
    execFileSync(process.env.QUANTLAB_TEST_PYTHON || "python3.13",
      ["-I", "-B", path.join(__dirname, "render.py"), folder],
      {stdio:"inherit", env:{...process.env, QL_HOME:path.join(tmp, "synthetic")}});
    browser = await chromium.launch({channel:"chrome", headless:true, args:["--disable-background-networking"]});
    for (const mobile of [false, true]) {
      for (const light of [false, true]) await check(browser, folder, mobile, light);
    }
  } finally {
    if (browser) await browser.close();
    fs.rmSync(tmp, {recursive:true, force:true});
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
