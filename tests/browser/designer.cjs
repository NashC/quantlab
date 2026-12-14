"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const {execFileSync} = require("node:child_process");

async function checkDesigner(page, open, audit, mobile) {
  await open("designer.html");
  const activate = selector => mobile ? page.tap(selector) : page.locator(selector).press("Enter");
  const save = page.locator("#save");
  const download = async () => {
    const [file] = await Promise.all([page.waitForEvent("download"), activate("#save")]);
    assert.equal(file.suggestedFilename(), "q2-draft.json");
    const path = await file.path();
    const draft = JSON.parse(fs.readFileSync(path, "utf8"));
    assert.equal(draft.decision, "draft");
    assert.equal(draft.handoff.synthetic, true);
    assert.equal(draft.handoff.question, "Q2");
    assert.equal(draft.handoff.research_authorized, false);
    const checked = JSON.parse(execFileSync(process.env.QUANTLAB_TEST_PYTHON || "python3.13",
      ["-I", "-B", "-m", "quantlab.workspace_designer", "--draft", path], {encoding:"utf8"}));
    assert.deepEqual(checked, draft.config);
    await file.delete();
    return checked;
  };
  await audit(page);
  assert.equal(await page.locator("a").first().getAttribute("href"), "index.html#Q2");
  assert.match(await page.locator("header").innerText(), /Synthetic exercise/);
  const original = await download();
  assert.equal(original.benchmark, "spy80");
  assert.deepEqual(original.portfolios.spy60.weights, {SPY:"0.6", BIL:"0.4"});
  assert.deepEqual(original.portfolios.spy100.weights, {SPY:"1"});
  assert.equal(original.fee_bp, "5");
  await page.fill("#fee_bp", "0005.0000");
  await page.fill("#slippage_bp", "0.00");
  assert.match(await page.locator("#feedback").innerText(), /Q2 proposal/);
  assert.deepEqual(await download(), original);
  for (const value of ["", "-1", "30.4", "80", "101"]) {
    await page.fill("#mix1", value);
    assert.ok(await save.isDisabled());
  }
  await page.fill("#mix1", "55");
  await page.fill("#fee_bp", "9999.9");
  await page.fill("#slippage_bp", "0.1");
  assert.ok(await save.isDisabled());
  await page.fill("#fee_bp", "3.25");
  assert.match(await page.locator("#feedback").innerText(), /Exploratory variant/);
  const edited = await download();
  assert.equal(edited.fee_bp, "3.25");
  assert.deepEqual(edited.portfolios.spy55.weights, {SPY:"0.55", BIL:"0.45"});
  assert.ok(!edited.portfolios.spy60);
  await activate("button[type=reset]");
  await activate("form summary");
  assert.deepEqual(JSON.parse(await page.locator("#preview").innerText()), original);
  await activate("footer summary");
  await audit(page);
}

module.exports = {checkDesigner};
