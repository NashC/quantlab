"use strict";
const assert = require("node:assert/strict");

async function lab(page, activate, audit, mobile) {
  const loc = s => page.locator(s);
  const read = s => loc(s).innerText();
  const pick = (id, value) => loc("#" + id).selectOption(value);
  async function check(name) {
    const viewport = page.viewportSize();
    assert.equal(await loc('[role="tabpanel"]:visible').count(), 1);
    assert.equal(await loc('[role="tabpanel"]:visible').getAttribute("id"), "lab-" + name);
    assert.equal(await loc('[role="tab"][aria-selected=true]').getAttribute("id"), "tab-" + name);
    assert.equal(await loc('[role="tab"]').evaluateAll(tabs =>
      tabs.every(tab => tab.tabIndex === (tab.getAttribute("aria-selected") === "true" ? 0 : -1))), true);
    await audit(page);
    if (mobile) {
      await page.setViewportSize({...viewport, width:320});
      await audit(page);
      await page.setViewportSize(viewport);
    }
  }

  assert.equal(await read(".badge"), "Synthetic");
  await check("allocation");
  assert.equal(await read("#alloc-weight-BIL"), "60.00%");
  assert.equal(await read("#alloc-volatility"), "0.134%");
  if (mobile) await activate("#alloc-risk");
  else await loc("#tab-allocation").press("ArrowRight");
  await check("risk");
  const cards = () => loc(".risk-cards strong").allInnerTexts();
  assert.deepEqual(await cards(), ["1.025×", "12.3%", "29.9%", "89.9%"]);
  assert.deepEqual(await loc(".risk-matched td").allInnerTexts(),
    ["119", "0", "0", "0", "0", "0", "880", "0", "1"]);
  assert.match(await read(".risk-matched"), /-5.72 pp/);
  assert.match(await read(".risk-matched"), /2.61 pp/);
  await pick("risk-threshold", "10%");
  assert.equal((await cards())[2], "0.0%");
  assert.equal(await loc(".risk-cards b").nth(2).innerText(), "Equal weight 1.4%");
  await activate("#risk-edit");
  await pick("alloc-method", "minimum_variance");
  await pick("alloc-cap", "40");
  await pick("alloc-floor", "10");
  await pick("alloc-shrink", "100");
  await activate("#alloc-risk");
  assert.equal(await read("#risk-method"), "Minimum variance");
  assert.equal(await read("#risk-weights"), "BIL 40.00% · IEF 40.00% · SPY 20.00%");
  assert.deepEqual(await cards(), ["1.045×", "13.4%", "0.0%", "88.7%"]);
  await pick("risk-model", "gaussian_log");
  // Gaussian SVD signs can change between numerical libraries. Compare the
  // displayed model to this build's own Gaussian sample, without fixing a sign.
  const expected = await page.evaluate(() => {
    const {results, links} = window.labData.risk;
    const data = results[links["10/40/100"].minimum_variance].models.gaussian_log;
    return (100 * data.terminal_loss_frequency).toFixed(1) + "%";
  });
  assert.equal((await cards())[1], expected);
  await activate("#lab-risk summary");
  assert.match(await read("#risk-spec"), /10\.0% to 40\.0%/);
  await check("risk");

  await activate("#tab-macro");
  assert.equal(await read("#macro-cpi strong"), "1.98%");
  assert.equal(await read("#macro-credit strong"), "Missing");
  assert.equal(await loc("#macro-chart circle[fill=none]").count(), 1);
  await activate("#macro-history summary");
  assert.equal(await read("#macro-history tr:last-child td:last-child"), "2024-02-14");
  await check("macro");
  await activate("#macro-history summary");
  await activate("#macro-credit");
  await activate("#macro-history summary");
  assert.equal(await loc("#macro-history td:text-is('Missing')").count(), 2);
  await pick("macro-decision", "2024-02-14");
  assert.equal(await read("#macro-vintage"), "2024-02-13");
  assert.equal(await read("#macro-cpi strong"), "3.00%");
  assert.equal(await read("#macro-credit strong"), "26 bp");
  await pick("macro-decision", "2024-02-16");
  assert.equal(await read("#macro-credit strong"), "24 bp");
  assert.equal(await read("#macro-history tr:last-child td:last-child"), "2024-02-15");
  assert.equal(await loc("#macro-history td:text-is('Missing')").count(), 1);
  await activate("#macro-jobs");
  assert.match(await read(".macro-review"), /3\.90% → 4\.20%/);
  await check("macro");

  await activate("#tab-stats");
  assert.equal(await read("#stats-mean"), "−0.944 bp");
  assert.equal(await read("#stats-interval"), "−3.670 to +1.782 bp");
  await pick("stats-band", "basic_ci");
  assert.equal(await read("#stats-interval"), "−3.780 to +1.587 bp");
  await activate(".stats-row:last-child");
  assert.equal(await read("#stats-mean"), "−0.946 bp");
  assert.equal(await read("#stats-holm"), "1.0000");
  assert.equal(await loc("#stats-shrinkage").inputValue(), "1");
  assert.match(await read("#stats-gaps"), /Return gap −2.33 pp · Drawdown relief \+3.89 pp/);
  await check("stats");
  await activate("footer summary");
  assert.match(await read("#lab-id"), /^[a-f0-9]{64}$/);
  if (mobile) await activate("#tab-allocation");
  else await loc("#tab-stats").press("Home");
  assert.equal(await loc("#alloc-cap").inputValue(), "40");
  await activate("#tab-stats");
  await activate("#stats-inspect");
  await check("allocation");
  assert.equal(await loc("#alloc-method").inputValue(), "risk_parity");
  assert.equal(await loc("#alloc-shrink").inputValue(), "100");
  assert.equal(await loc("#alloc-floor").inputValue(), "0");
  assert.equal(await loc("#alloc-cap").inputValue(), "60");
  await pick("alloc-cap", "100");
  assert.equal(await read("#alloc-share-IEF"), "33.33%");
  assert.equal(await read("#alloc-sample-IEF"), "27.91%");
  await pick("alloc-method", "minimum_variance");
  assert.equal(await read("#alloc-sample-IEF"), "-0.25%");
  await pick("alloc-method", "equal_weight");
  await activate("#alloc-risk");
  assert.match(await read("#risk-pair-summary"), /every path/);
  assert.equal(await loc(".risk-matched td").nth(4).innerText(), "1000");
  await activate("#risk-edit");
  await activate("#alloc-reset");
  assert.equal(await read("#alloc-weight-BIL"), "60.00%");
  await check("allocation");
  if (!mobile && await loc("html").evaluate(el => el.classList.contains("dark"))) {
    assert.equal(await page.evaluate(checkEverySetting), 756);
  }
}

// Independently resolve the expected report by its actual weights. A stale
// index, misrouted event or stale model after a threshold change must fail.
function checkEverySetting() {
  const {allocation, risk} = window.labData;
  const set = (id, value) => {
    const node = document.getElementById(id);
    node.value = value;
    node.dispatchEvent(new Event("change", {bubbles:true}));
  };
  const read = selector => Array.from(document.querySelectorAll(selector), el => el.textContent.trim());
  const pct = v => (100*v).toFixed(1) + "%";
  let checked = 0;
  for (const [key, methods] of Object.entries(allocation.cases)) {
    const [floor, cap, shrink] = key.split("/");
    set("alloc-floor", floor);
    set("alloc-cap", cap);
    set("alloc-shrink", shrink);
    for (const [method, fit] of Object.entries(methods)) {
      set("alloc-method", method);
      const expected = risk.results.find(row => allocation.symbols.every(s => +row.weights[s] === +fit.weights[s]));
      for (const [model, summary] of Object.entries(expected.models)) {
        set("risk-model", model);
        for (const [threshold, rate] of Object.entries(summary.drawdown_at_least)) {
          set("risk-threshold", threshold);
          const values = [summary.terminal_wealth_multiple.p50.toFixed(3) + "×",
            pct(summary.terminal_loss_frequency), pct(rate), pct(summary.underwater_at_horizon.frequency)];
          if (read(".risk-cards strong").join() !== values.join() ||
              read(".risk-matched td").join() !== summary.vs_first.counts.flat().join())
            throw Error([key, method, model, threshold].join(" "));
          checked++;
        }
      }
    }
  }
  return checked;
}

module.exports = {lab};
