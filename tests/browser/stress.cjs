"use strict";
const assert = require("node:assert/strict");

async function stress(page, activate, audit, mobile) {
  const loc = selector => page.locator(selector);
  const select = (id, value) => loc("#"+id).selectOption(value);
  const text = id => loc("#"+id).innerText();
  assert.equal(await text("scenario-title"), "Equity crash");
  assert.match(await text("checks"), /240 paths verified across 66,648 closes/);
  await audit(page);
  await select("step","0");
  await select("cost","free");
  await select("control","passive");
  // 80% of -34% plus 20% of +0.1%. No frictions, no rebalance.
  const benchmark = loc("#episodes tbody tr").last();
  assert.equal(await benchmark.locator("td").nth(3).innerText(), "-27.18%");
  assert.match(await text("keys"), /80\/20 SPY\/BIL\s+-27.18%/);
  await select("metric","loss");
  await loc("#inspect").press("End");
  assert.equal(await text("cursor"), "Session 252");
  assert.match(await text("keys"), /0.00%/);
  await activate("#joint_decline");
  assert.match(await text("episodes"), /Open/);
  await activate("#inflation");
  assert.match(await text("study-table"), /Tightening/);
  await select("method","minimum");
  await select("step","21");
  await select("delay","2");
  await select("cost","wide");
  await activate("#charges + details summary");
  assert.match(await text("breakdown"), /IEF 6/);
  await activate("#walk");
  assert.ok(await loc("#step").isHidden());
  assert.equal(await loc("#study-table tbody tr").count(), 8);
  assert.equal(await loc("#study-table tbody tr").nth(1).locator("td").nth(3).innerText(), "2023-04-11");
  assert.match(await text("allocation"), /Minimum variance/);
  await select("lookback","126");
  assert.equal(await loc("#grid tbody tr").count(), 9);
  assert.equal(await loc("#grid .current").count(), 0);
  await activate("#sensitivity summary");
  await activate("#checks + details summary");
  await audit(page);
  if (mobile) {
    const viewport = page.viewportSize();
    await page.setViewportSize({...viewport,width:320});
    await page.waitForFunction(() => document.querySelector("#graph svg").viewBox.baseVal.width ===
      document.querySelector("#graph").clientWidth);
    await audit(page);
    await page.setViewportSize(viewport);
  }
  await activate("#equity_crash");
  assert.equal(await loc("#step").inputValue(),"21");
  await audit(page);
}

module.exports = {stress};
