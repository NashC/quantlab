"use strict";
// The browser, its profile, all pages and downloads are disposable. No server is started.
const assert = require("node:assert/strict");
const {execFileSync} = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const {pathToFileURL} = require("node:url");
const {chromium} = require("playwright");
const {stress} = require("./stress.cjs");
const {lab} = require("./lab.cjs");
const {portfolio} = require("./portfolio.cjs");
const {accounting} = require("../fixtures/dashboard-hand.cjs");

async function audit(page) {
  // Check real accessible names, including icon-only controls and native form labels.
  for (const role of ["button", "combobox", "link", "slider", "spinbutton", "tab"]) {
    const unnamed = page.getByRole(role, {name: "", exact: true});
    assert.deepEqual(await unnamed.evaluateAll(nodes => nodes.map(n => n.outerHTML.slice(0, 120))), []);
  }
  const issues = await page.evaluate(width => {
    const problems = [];
    const clipped = (mode, delta) => (mode === "clip" || mode === "hidden") && delta > 1;
    // Mobile Chrome can widen innerWidth to fit overflowing content. Compare
    // against the configured device width so that a zoomed-out page fails.
    if (document.documentElement.scrollWidth > width || innerWidth > width)
      problems.push("page wider than " + width + "px");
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
            el.closest("[inert],[aria-hidden=true]") || (el.tabIndex < 0 && !el.hasAttribute("data-bin") &&
              !el.matches('[role="tab"][aria-selected="false"]')))
          problems.push("unreachable " + el.outerHTML.slice(0, 80));
      }
    }
    return problems;
  }, page.viewportSize().width);
  assert.deepEqual(issues, [], page.url());
}

async function pan(page, mobile) {
  const selected = page.locator("#overviewNav .selection");
  await selected.evaluate(el => el.scrollIntoView({block:"center"}));
  const box = await selected.boundingBox();
  const from = box.x + box.width / 2, to = box.x + box.width / 4, y = box.y + box.height / 2;
  if (mobile) {
    // Playwright's touchscreen API only taps. Send a real Chrome touch sequence
    // so the browser handles hit testing, pointer capture and touch-action.
    const session = await page.context().newCDPSession(page);
    const touch = (type, x) => session.send("Input.dispatchTouchEvent",
      {type, touchPoints: x == null ? [] : [{x, y}]});
    try {
      await touch("touchStart", from);
      await touch("touchMove", to);
      await touch("touchEnd");
    } finally {
      await session.detach();
    }
  } else {
    await page.mouse.move(from, y);
    await page.mouse.down();
    await page.mouse.move(to, y, {steps:4});
    await page.mouse.up();
  }
}

async function traces(page, activate, id, key) {
  const loc = s => page.locator(s);
  const before = await loc("#overviewNav output").innerText();
  for (const [metric,card] of [["cagr",accounting.cards[1]],["max_drawdown",accounting.cards[2]]]) {
    const trigger = '#cards [data-tip="' + metric + '"]';
    await activate(trigger);
    const trace = loc('#content [data-metric="' + metric + '"]');
    assert.equal(await trace.locator(".metric-gap").innerText(), card[key]);
    assert.equal(await trace.locator('[data-path="0"] strong').innerText(), card.value);
    assert.equal(await loc("#info").evaluate(el=>el.scrollTop),0);
    const benchmark = trace.locator('[data-path="' + id + '"]');
    if (metric === "cagr") {
      assert.match(await trace.innerText(), /365\.25 \/ 8/);
      assert.match(await benchmark.innerText(), /\$100\.05/);
    } else {
      assert.match(await benchmark.innerText(), /Unrecovered/);
      assert.equal(await benchmark.locator("[data-close]").count(), id === 1 ? 1 : 2);
      assert.equal(await trace.locator('[data-path="0"] [data-close]').count(), 2);
      const peak = benchmark.locator("dt:text-is('Peak') + dd");
      assert.match(await peak.innerText(), id === 1 ? /Initial cash/ : /Dec 21, 2026/);
      assert.match(await trace.locator('[data-path="0"] dt:text-is("Recovery") + dd').innerText(), /Dec 22, 2026/);
    }
    await activate("#content summary");
    const detail = trace.locator("details");
    const label = metric === "cagr" ? "Final close · 2026-12-22" : "Trough · 2026-12-21";
    const saved = await detail.locator('dt:text-is("' + label + '") + dd code').first().innerText();
    near(saved, accounting.wealth[0][metric === "cagr" ? 6 : 5]);
    assert.ok(saved.length > 20, "retain the archived decimal");
    assert.ok(await loc("#info").evaluate(el => el.scrollWidth <= el.clientWidth));
    await page.keyboard.press("Escape");
    await loc("#info").waitFor({state:"hidden"});
    assert.equal(await loc("#overviewNav output").innerText(), before);
  }
}

const signedFixed = x => (x > 0 ? "+" : "") + x.toFixed(2);

async function heatmap(page, activate, daily) {
  const loc = s => page.locator(s);
  const bounds = () => loc("#timelineNav [role=slider]").evaluateAll(
    els => els.map(el => Number(el.getAttribute("aria-valuenow"))));
  const original = await bounds();
  await loc("#measure").selectOption("volatility");
  await loc("#stack").press("Home");
  const pin = await loc("#session").innerText();
  const ends = new Map(daily.map((row,i) => [row.session.slice(0,7),i]));
  for (const [id,key] of [["1","buy_hold_spy"],["2","buy_hold_80_20"]]) {
    await loc("#baseline").selectOption(id);
    assert.match(await loc("#heatmap h2").innerText(), id === "1" ? /SPY/ : /80\/20/);
    for (const years of [1,3,5]) {
      await activate('#heatHorizon button[value="' + years + '"]');
      const cells = await loc("#heatmap [data-month]").evaluateAll(nodes => nodes.map(el =>
        [el.dataset.month, +el.dataset.start, +el.dataset.end, el.innerText]));
      const n = years * 252;
      assert.equal(cells.length, [...ends.values()].filter(i => i>=n).length);
      assert.equal(new Set(cells.map(row => row[0])).size, cells.length);
      for (const [month,start,end,text] of cells) {
        assert.equal(end, ends.get(month));
        assert.equal(start, end - n);
        const factor = asset => (daily[end][asset]/daily[start][asset]) ** (1/years);
        const gap = factor("trend") - factor(key);
        // The demo has proportional SPY stretches. Tiny differences in
        // independently rounded balances fall within the documented tie rule.
        assert.equal(text, Math.abs(gap) <= 8*Number.EPSILON ? "0.00" : signedFixed(100*gap));
      }
    }
  }
  const first = loc("#heatmap tbody tr:last-child td:first-of-type");
  assert.equal(await first.innerText(), "");
  assert.ok(await first.evaluate(el => el.hasAttribute("data-partial")));
  const scroller = loc("#heatmap .scroll");
  const offset = await scroller.evaluate(el => el.scrollLeft=el.scrollWidth-el.clientWidth);
  await loc("#baseline").selectOption("1");
  assert.equal(await scroller.evaluate(el => el.scrollLeft), offset);
  await loc("#baseline").selectOption("2");
  await activate("#heatHorizon button[value='3']");
  assert.equal(await scroller.evaluate(el => el.scrollLeft), offset);
  await activate("#heatHorizon button[value='5']");
  const selected = "#heatmap [data-month='2015-12']";
  await loc(selected).press("Home");
  assert.ok(await loc("#heatmap [data-month='2015-01']:focus").isVisible());
  await activate(selected);
  assert.deepEqual(await bounds(), [daily.length-1261,daily.length-1]);
  assert.equal(await loc("#session").innerText(), "Dec 31, 2015");
  assert.equal(await loc("#measure").inputValue(), "growth");
  assert.equal(await loc("#horizon [aria-pressed=true]").innerText(), "5Y");
  await activate("#fitWindow");
  assert.deepEqual(await bounds(), original);
  assert.equal(await loc("#session").innerText(), pin);
  assert.equal(await loc("#measure").inputValue(), "volatility");
  await activate("nav [href='#overview']");
  await activate("#cards [data-tip=max_drawdown]");
  await page.keyboard.press("Escape");
  await activate("#traceRange");
  await loc("#timeline").waitFor();
  assert.equal(await loc("#session").innerText(), pin);
  assert.ok(await loc("#release").isVisible());
  assert.deepEqual(await bounds(), original);

  // The final close is outside this panned range. Follow it, then restore
  // exactly the range and the pinned close that were in use before the jump.
  await activate("nav [href='#overview']");
  await activate("#cards [data-tip=cagr]");
  await activate("#content [data-path='0'] [data-close]");
  await loc("#timeline").waitFor();
  assert.deepEqual(await bounds(), [0,daily.length-1]);
  assert.equal(await loc("#session").innerText(), "Dec 31, 2015");
  await activate("#fitWindow");
  assert.deepEqual(await bounds(), original);
  assert.equal(await loc("#session").innerText(), pin);
  assert.ok(await loc("#release").isVisible());
}

async function waterfall(page, activate, daily) {
  await activate("nav [href='#diagnostics']");
  await page.locator("#diagnostics").waitFor();
  const ratio = daily.at(-1).trend / daily.at(-1).buy_hold_spy;
  const chart = page.locator("#attribution");
  assert.match(await chart.locator("h2").innerText(), /vs SPY/);
  assert.equal(await chart.locator(".wf-ratio").innerText(), ratio.toFixed(4) + "×");
  assert.equal(await chart.locator(".wf-relative").innerText(), signedFixed(100*(ratio-1)) + "%");
  await activate("#attribution summary");
  const inputs = await chart.locator("details code").allInnerTexts();
  assert.equal(inputs.length, 6);
  assert.ok(inputs.every(v=>v.length>20));
  near(inputs[4], +daily.at(-1).trend);
  near(inputs[5], +daily.at(-1).buy_hold_spy);
  const values = await chart.locator(".wf-value").allInnerTexts();
  assert.deepEqual(values, inputs.slice(0,4).map(v=>signedFixed(Number(v)*100)));
  assert.equal(values.length, 4);
  assert.equal(values[3], signedFixed(100*Math.log(ratio)));
  assert.ok(Math.abs(+values[0] + +values[1] + +values[2] - 100*Math.log(ratio)) <= .015);
  assert.ok(await page.locator(".breakdown .contributions .highlight").isVisible());
  const mix = Math.log(daily.at(-1).trend / daily.at(-1).buy_hold_80_20);
  assert.equal(await page.locator(".breakdown .result:text('all years') b").innerText(), signedFixed(100*mix));
  await audit(page);
}

async function demo(page, activate, mobile) {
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
  const end = loc("#overviewNav [data-part=end]");
  const index = async slider => Number(await slider.getAttribute("aria-valuenow"));
  const first = await index(start), last = await index(end);
  assert.ok(first > 0);
  // The handles must never cross, even if the requested date is out of range.
  await start.press("End");
  assert.equal(await index(start), last - 1);
  await end.press("Home");
  assert.equal(await index(end), last);
  await activate("#overviewNav .resetRange");
  assert.deepEqual([await index(start), await index(end)], [0, last]);
  await activate("#ranges button:text-is('3Y')");
  await pan(page, mobile);
  const left = await index(start), right = await index(end);
  assert.ok(left > 0 && left < first);
  assert.equal(right - left, last - first);
  await start.press("ArrowRight");
  assert.equal(await index(start), left + 1);
  const range = await loc("#overviewNav output").innerText();
  await activate("#traceRange");
  await loc("#timeline").waitFor();
  assert.equal(await loc("#spanLabel").innerText(), range);
  assert.deepEqual(await loc("#timelineNav [role=slider]").evaluateAll(
    sliders => sliders.map(el => Number(el.getAttribute("aria-valuenow")))), [left+1, right]);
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
  await heatmap(page, activate, daily);
  await waterfall(page, activate, daily);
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

// The same portfolio table transposes on the phone. Read only the visible
// version so a missing or mislabeled value in either layout fails the test.
async function portfolioRow(page, label) {
  const rows = await page.locator("#measures table:visible").evaluate(table =>
    Array.from(table.rows, row => Array.from(row.cells, cell => cell.innerText.trim())));
  if (rows[0][0] === "Metric") return rows.find(row => row[0] === label).slice(1);
  const column = rows[0].indexOf(label);
  assert.ok(column > 0, label);
  return rows.slice(1).map(row => row[column]);
}

async function hand(page, activate) {
  const loc = s => page.locator(s);
  const {cards, losses, dates, trades, wealth, held} = accounting;
  assert.equal(await loc("#stage").innerText(), "Synthetic fixture");
  await activate("#dates");
  const from = page.getByLabel("From", {exact:true});
  const through = page.getByLabel("Through", {exact:true});
  assert.equal(await through.inputValue(), dates.at(-1));
  await from.fill("2026-12-13");
  assert.ok(await loc("#applyDates").isDisabled());
  await from.fill(dates.at(-1));
  assert.ok(await loc("#applyDates").isDisabled());
  await from.fill(dates.at(-2));
  await activate("#applyDates");
  assert.equal(await loc("#legend b").first().innerText(), "+2.00%");
  await loc("#frequency").selectOption("21");
  assert.match(await loc("#returnBody").innerText(), /at least 22 closes/);
  await audit(page);
  for (const [id, key] of [[1,"spy"],[2,"mix"]]) {
    await loc("#baseline").selectOption(String(id));
    await traces(page, activate, id, key);
    assert.deepEqual(await loc(".metric strong").allInnerTexts(), cards.map(c => c.value));
    assert.deepEqual(await loc(".metric small b").allInnerTexts(), cards.map(c => c[key]));
    await activate("#traceRange");
    await loc("#timeline").waitFor();
    await loc("#stack").press("Home");
    assert.equal(await loc("#session").innerText(), "Dec 21, 2026");
    assert.deepEqual(await loc("#stack .lane:nth-child(2) b").allInnerTexts(),
      [0,id].map(i => (losses[i][5]*100).toFixed(2) + "%"));
    assert.ok(await loc("#measure").isDisabled());
    assert.equal(await loc("#heatHorizon button:enabled").count(), 0);
    assert.match(await loc("#heatBody").innerText(), /253 saved closes/);
    await activate("nav [href='#overview']");
    await loc("#overview").waitFor();
  }

  // Older archives can have balances without a saved attribution.
  await activate("nav [href='#diagnostics']");
  await loc("#endingComparison").waitFor();
  assert.match(await loc("#diagnostics").innerText(), /no saved diagnostics/);
  assert.equal(await loc("#attribution, [data-effect]").count(), 0);
  const ratio = wealth[0].at(-1) / wealth[1].at(-1);
  assert.equal(await loc("#endingComparison .wf-ratio").innerText(), ratio.toFixed(4) + "×");
  assert.equal(await loc("#endingComparison .wf-relative").innerText(), signedFixed(100*(ratio-1)) + "%");
  await audit(page);
  await activate("nav [href='#overview']");
  await loc("#overview").waitFor();

  // Five SPY intervals out of six versus five closes out of seven.
  assert.deepEqual(await portfolioRow(page, "SPY exposure"), ["83.3%", "100.0%", "79.7%"]);
  await activate("#comparison button:text-is('Exposure & costs')");
  assert.deepEqual(await portfolioRow(page, "SPY mean"), ["71.4%", "100.0%", "79.4%"]);
  assert.deepEqual(await portfolioRow(page, "Fees"), ["$0.15", "$0.05", "$0.05"]);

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

async function health(page, activate, embedded, state) {
  if (embedded) {
    await activate("#market-health > summary");
    assert.match(await page.locator("#research-source").innerText(),
      /Invented data · Jan 7, 2008 – Dec 31, 2015 · Snapshot [a-f0-9]{12}/);
  }
  assert.equal(await page.locator("#market-health > summary b").innerText(),
    state === "Current" ? "Clear" : "Attention");
  if (state === "Stale") {
    assert.match(await page.locator("#mh-daily").innerText(), /2026-12-15 session is now due/);
    assert.doesNotMatch(await page.locator("#market-health").innerText(), /Daily missed/);
  }
  const refs = page.getByRole("region", {name: "Reference data"});
  assert.deepEqual(await refs.locator("tbody tr td:first-child").allInnerTexts(), ["Treasury curve", "Treasury bills"]);
  if (state === "Unavailable") {
    assert.equal(await refs.locator(".mh-Review").count(), 1);
    assert.equal(await refs.locator(".mh-Verified").count(), 1);
    assert.match(await refs.innerText(), /1 inserted · First change 2026-12-07/);
  } else {
    assert.equal(await refs.locator(state === "Stale" ? ".mh-Stale" : ".mh-Verified").count(), 2);
  }
  // The last columns must remain accessible when they are off screen.
  const region = page.getByRole("region", {name:"Daily ETF coverage"});
  if (await region.evaluate(el => el.scrollWidth > el.clientWidth)) {
    assert.equal(await region.evaluate(el => el.tabIndex), 0);
    await region.press("ArrowRight");
    await page.waitForFunction(() => document.querySelector("#mh-daily .mh-scroll").scrollLeft > 0);
  }
  const rows = region.locator("tbody tr");
  await rows.first().waitFor();
  const symbols = ["SPY","BIL","QQQ","IWM","EFA","EEM","TLT","IEF","GLD","VNQ"];
  assert.deepEqual((await rows.locator("td:first-child").allInnerTexts()).sort(), symbols.sort());
  for (const row of await rows.all()) {
    const [symbol, ...cells] = await row.locator("td").allInnerTexts();
    const scope = ["SPY","BIL"].includes(symbol) ? "Bars + dividends + splits" : "Bars only";
    assert.deepEqual(cells, state === "Unavailable" ? Array(5).fill("Unavailable")
      : [state, "2026-12-14", scope, "Baseline", "None"], symbol);
  }
  await audit(page);
}

async function study(page, activate) {
  const loc = selector => page.locator(selector);
  assert.equal(await loc(".badge").innerText(), "Synthetic example");
  const endValues = await loc('[aria-label="Full period at 5 bp"] tbody td:first-of-type').allInnerTexts();
  assert.equal(endValues.length, 4);
  assert.deepEqual(await loc("#readout strong").allInnerTexts(), endValues);
  const difference = await loc("#paths").evaluate(node => {
    const {paths} = JSON.parse(node.textContent);
    return paths[0].wealth.at(-1) - paths[2].wealth.at(-1);
  });
  const amount = Math.abs(difference).toLocaleString("en-US", {style:"currency", currency:"USD"});
  const comparison = loc('table[aria-label="Intermediate Treasuries versus bills"]');
  assert.equal(await comparison.locator("td").first().innerText(), (difference < 0 ? "−" : "+") + amount);
  await activate('[data-measure="drawdown"]');
  await loc("#session").press("Home");
  assert.equal(await loc("#mark").innerText(), "2022-01-03");
  assert.deepEqual(await loc("#readout strong").allInnerTexts(), Array(4).fill("-0.05%"));
  await activate('[data-measure="rolling"]');
  await loc("#session").press("Home");
  assert.equal(await loc("#mark").innerText(), "2023-01-04");
  const firstWindow = await loc("#paths").evaluate(node => JSON.parse(node.textContent).paths.map(
    p => ((p.wealth[252] / p.wealth[0] - 1) * 100).toFixed(2) + "%"));
  assert.deepEqual(await loc("#readout strong").allInnerTexts(), firstWindow);
  await loc("#session").press("End");
  assert.equal(await loc("#mark").innerText(), "2024-12-31");
  await activate("#sensitivity summary");
  assert.equal(await loc("#sensitivity tbody tr").count(), 4);
  await activate("#evidence summary");
  assert.match(await loc("#evidence").innerText(), /[a-f0-9]{64}/);
  assert.doesNotMatch(await loc("#evidence").innerText(), /Registration SHA|Release SHA/);
  const summary = loc("#rolling-summary");
  assert.match(await summary.innerText(), /501 windows/);
  assert.match(await summary.innerText(), /Unavailable until 1,261 closes/);
  const robust = await loc("#paths").evaluate(node => {
    const [p, b] = JSON.parse(node.textContent).paths.map(x => x.wealth);
    const intervals = (w, n) => w.slice(n).map((end, i) => end / w[i] - 1);
    const ref = intervals(b, 252);
    const wins = intervals(p, 252).filter((r, i) => r > ref[i]).length;
    const down = intervals(b, 1), daily = intervals(p, 1);
    const sum = rows => rows.reduce((a,r,i) => a + (down[i] < 0 ? r : 0), 0);
    return [wins / ref.length, sum(daily) / sum(down)].map(x => (x * 100).toFixed(1) + "%");
  });
  assert.equal(await summary.locator("tbody td").first().innerText(), robust[0]);
  const relative = await loc("#paths").evaluate(node => {
    const {dates, paths} = JSON.parse(node.textContent);
    const [a, b] = paths.map(p => p.wealth);
    const gaps = a.slice(252).map((end, i) => end / a[i] - b[i+252] / b[i]);
    const least = Math.min(...gaps), start = gaps.indexOf(least);
    return [(least * 100).toFixed(2) + " pp", dates[start] + " → " + dates[start+252]];
  });
  const spread = loc('table[aria-label="1 year · 252 intervals versus 80/20"] tbody tr').first();
  assert.deepEqual((await spread.locator("td").allInnerTexts()).slice(2,4), relative);
  const capture = loc('table[aria-label="Daily capture and recovery"]');
  assert.equal(await capture.locator("tbody td").nth(1).innerText(), robust[1]);
  const replay = loc('#replay table[aria-label="Synthetic example replay"] tbody tr');
  assert.equal(await replay.count(),4);
  const eventReturns = await loc("#paths").evaluate(node => JSON.parse(node.textContent).paths.map(
    p => 100*(p.wealth[63]/p.wealth[0]-1)));
  for (const [index,gain] of eventReturns.entries()) {
    const cells = await replay.nth(index).locator("td").allInnerTexts();
    assert.ok(Math.abs(parseFloat(cells[0]) - gain) < .005001);
    const pieces = cells.slice(1,4).reduce((v,s)=>v+(s==="—"?0:parseFloat(s)),0);
    assert.ok(Math.abs(pieces - gain) < .015001);
  }
  const declines = loc('#replay table[aria-label="Synthetic example peak to trough"] tbody tr');
  const worst = await loc("#paths").evaluate(node => JSON.parse(node.textContent).paths.map(p=>{
    let peak = p.wealth[0], low = 0;
    for (const value of p.wealth.slice(0,64)) {
      peak = Math.max(value,peak);
      low = Math.min(low,100*(value/peak-1));
    }
    return low;
  }).filter(x=>x<0));
  assert.ok(worst.length > 0);
  assert.equal(await declines.count(),worst.length);
  for (const [i,loss] of worst.entries()) {
    const cells = await declines.nth(i).locator("td").allInnerTexts();
    assert.ok(Math.abs(parseFloat(cells[4])-loss)<.005001);
    assert.ok(Math.abs(cells.slice(1,4).reduce((sum,s)=>sum+(s==="—"?0:parseFloat(s)),0)-loss)<.015001);
  }
  const stress = loc("table[aria-label='Common stress returns']");
  assert.equal(await stress.getByText("Unavailable").count(), 12);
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
    await open("stress");
    await stress(page, activate, audit, mobile);
    await open("lab");
    await lab(page, activate, audit, mobile);
    await open("study");
    await study(page, activate);
    if (mobile) {
      await page.evaluate(() => {
        window.addEventListener("resize", () => {
          window.studyResizeWidth = document.documentElement.scrollWidth;
        }, {once:true});
      });
      await page.setViewportSize({...viewport, width:320});
      await page.waitForFunction(() => window.studyResizeWidth !== undefined);
      assert.equal(await page.evaluate(() => window.studyResizeWidth), 320, "Overflow before chart redraw");
      await audit(page);
      await page.setViewportSize(viewport);
    }
    await open("portfolio");
    await portfolio(page, activate, audit);
    if (mobile) {
      await page.setViewportSize({...viewport, width:320});
      await audit(page);
      assert.ok(await page.locator('[data-summary="wealth"] td:last-child').isVisible());
      await page.setViewportSize(viewport);
    }
    await open("demo");
    await demo(page, activate, mobile);
    await open("gap");
    await activate("nav [href='#timeline']");
    await page.locator("#stack").press("End");
    assert.match(await page.locator("#cursorHint").innerText(), /Incomplete window/);
    assert.ok(await page.locator("#fitWindow").isHidden());
    assert.equal(await page.locator("#heatmap [data-month='2015-12']").count(),0);
    const csvRows = await csv(page, activate, "Rolling windows");
    assert.equal(csvRows.filter(row => row.end_close==="2015-12-31").length,0);
    assert.equal(csvRows.filter(row => row.end_close==="2015-12-30").length,3);
    await open("pending");
    await pending(page, activate);
    await page.emulateMedia({colorScheme: light ? "light" : "dark"});
    await open("readiness", false);
    assert.equal(await page.locator("#treasury h3").first().innerText(), "Blocked");
    assert.equal(await page.locator(".assets .asset").count(), 3);
    assert.match(await page.locator("#trend").innerText(), /Unknown/);
    assert.match(await page.locator(".assets").innerText(), /Splits · Missing · 1 uncovered/);
    await activate("#treasury > details summary");
    assert.match(await page.locator("#treasury > details").innerText(), /Qualification · [a-f0-9]{64}/);
    await activate(".asset details summary");
    assert.match(await page.locator(".asset details").innerText(), /2 missing closes/);
    await audit(page);
    await open("history", false);
    assert.equal(await page.locator("h1").innerText(), "Historical data quality");
    assert.equal(await page.locator(".fund").count(), 10);
    assert.equal(await page.locator("header .state").innerText(), "Blocked");
    assert.match(await page.locator("#SPY summary").innerText(), /Absent/);
    assert.match(await page.locator("#QQQ summary").innerText(), /Unverified/);
    await audit(page);
    assert.equal(await page.locator(".progress tbody tr").count(), 10);
    assert.match(await page.locator(".progress .heading").innerText(), /0 of 10 funds passed/);
    assert.match(await page.locator("#progress-SPY").innerText(), /Obtain price history/);
    const jump = "#progress-SPY a";
    if (mobile) await activate(jump);
    else await page.locator(jump).press("Enter");
    await page.locator("#checks-SPY").waitFor({state:"visible"});
    assert.match(await page.locator("#SPY .detail").innerText(), /Missing price history/);
    await activate("#SPY .detail a");
    assert.ok(page.url().endsWith("#progress-SPY"));
    if (mobile) await activate("#BIL summary");
    else await page.locator("#BIL summary").press("Enter");
    const findings = page.locator("#BIL .findings");
    assert.match(await findings.innerText(), /2007-06-04/);
    assert.match(await findings.innerText(), /return gap/);
    assert.match(await findings.innerText(), /consistent with price only/);
    assert.match(await page.locator(".staging").innerText(), /0 of 10 complete pairs/);
    assert.match(await page.locator(".staging").innerText(), /Cash dates matched · 0 of 1/);
    await activate(".inventory > details > summary");
    assert.match(await page.locator(".prompt").innerText(), /No snapshot closes for SPY/);
    assert.ok(await page.locator("#staged-SPY .delivery").isHidden());
    if (mobile) await activate("#staged-SPY summary");
    else await page.locator("#staged-SPY summary").press("Enter");
    assert.ok(await page.locator("#staged-SPY .delivery").isVisible());
    assert.match(await page.locator("#staged-SPY .paired").innerText(), /Adjacent return intervals · 0 of 3/);
    assert.match(await page.locator(".inventory").innerText(), /Staging only/);
    assert.match(await page.locator(".inventory").innerText(), /Invalid bar · 2007-06-04/);
    assert.equal(await page.locator(".staged").count(), 10);
    assert.match(await page.locator("#staged-SPY .delivery").innerText(), /0 of 4 usable/);
    assert.match(await page.locator("#staged-SPY .delivery").innerText(), /0 of 1 cash date matched exactly/);
    assert.ok(await page.locator("#staged-BIL .delivery").isHidden());
    await activate("#window summary");
    assert.match(await page.locator("#window").innerText(), /Incomplete ten-fund window/);
    await activate("footer summary");
    assert.match(await page.locator("footer dd").first().innerText(), /^[a-f0-9]{64}$/);
    await audit(page);
    if (mobile) {
      await page.setViewportSize({...viewport, width:320});
      await audit(page);
      await page.setViewportSize(viewport);
    }
    await open("registry/index", false);
    assert.equal(await page.locator("h1").innerText(), "Research registry");
    assert.match(await page.locator("header").innerText(), /Distinct input snapshots · 1/);
    const archived = page.locator("article[data-stage='frozen_historical']");
    assert.match(await archived.locator(".tag").innerText(), /Archived/i);
    assert.equal(await archived.locator("tbody tr").count(), 3);
    await audit(page);
    const disclosure = archived.locator("details > summary");
    if (mobile) await disclosure.tap();
    else await disclosure.press("Enter");
    assert.match(await archived.locator("details").innerText(), /--run [a-f0-9-]{36}/);
    await audit(page);
    await activate("article a");
    await page.locator("#notice").waitFor();
    if (light) await activate("#theme");
    assert.match(await page.locator("#notice").innerText(), /Archived/i);
    await activate("nav [href='#details']");
    await page.locator("#details").waitFor();
    assert.match(await page.locator("#details dt:text-is('Owner decision') + dd").innerText(), /Stop/);
    await audit(page);
    await activate("#details [href='index.html']");
    await page.getByRole("heading", {name:"Research registry", exact:true}).waitFor();
    await open("hand");
    await hand(page, activate);
    for (const [prefix, state] of [["", "Current"], ["missing-", "Unavailable"], ["stale-", "Stale"]]) {
      await open(prefix + "dashboard");
      await health(page, activate, true, state);
      if (!light) { // The standalone health page has no theme switch.
        await open(prefix + "health", false);
        await health(page, activate, false, state);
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

module.exports = {audit};
if (require.main === module) main().catch(error => { console.error(error); process.exitCode = 1; });
