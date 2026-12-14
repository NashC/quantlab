"use strict";
const assert = require("node:assert/strict");

async function checkWorkspace(page, open, audit, mobile) {
  await open("index.html");
  const activate = selector => mobile ? page.locator(selector).tap() : page.locator(selector).press("Enter");
  const selected = async id => {
    const section = page.locator("#study-" + id);
    await section.waitFor({state: "visible"});
    assert.equal(await page.locator("section:visible").count(), 1);
    return section.innerText();
  };
  assert.equal(await page.locator("h1").innerText(), "Research workspace");
  assert.match(await selected("Q1"), /Missing independent split evidence/);
  assert.match(await page.locator("#Q2").innerText(), /Ready for owner review/);
  await audit(page);
  for (const id of ["Q2", "Q1"]) {
    await activate("#" + id);
    const text = await selected(id);
    if (id === "Q2") {
      assert.match(text, /Review the exact evidence and rights/);
      assert.match(text, /Reconstructed returns/);
      assert.ok(await page.locator('[data-page="designer"]').isVisible());
    } else {
      assert.match(text, /Resolve the recorded findings/);
      assert.match(text, /Adjusted closes/);
      assert.ok(await page.locator('[data-page="designer"]').isHidden());
    }
    const panel = "#study-" + id;
    await activate(panel + " .sources summary");
    assert.match(await page.locator(panel + " .sources").innerText(), /[0-9a-f]{64}/);
    await audit(page);
    await activate(panel + ' [data-page="review"]');
    await page.waitForURL("**/review.html#" + id);
    await page.locator("#" + id).waitFor({state:"visible"});
    await page.goBack();
    assert.ok(page.url().endsWith("/index.html#" + id));
    assert.ok((await selected(id)).includes(id));
    await audit(page);
  }
}

module.exports = {checkWorkspace};
