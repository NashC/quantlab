"use strict";
const assert = require("node:assert/strict");
const {test} = require("node:test");
const {axis, describe, points} = require("../src/quantlab/dashboard/lab_stats.js");

const row = {
  mean_daily_excess: .0001, basic_ci:[.00001, .00018], simultaneous_ci:[-.00019, .00039],
  status:"ESTIMATED", p_one_sided:.02, p_holm:.06, reject_nonpositive:false,
  change_from_previous:.000121, sign_reversal:true
};

test("Switching estimation bands leaves the one-sided Holm decision intact", () => {
  const basic = describe(row, "basic_ci");
  const joint = describe(row, "simultaneous_ci");
  assert.equal(basic.mean, "+1.000 bp");
  assert.equal(basic.interval, "+0.100 to +1.800 bp");
  assert.equal(joint.interval, "−1.900 to +3.900 bp");
  assert.equal(basic.raw, "0.0200");
  assert.equal(joint.holm, "0.0600");
  assert.match(joint.outcome, /Insufficient/);
  assert.equal(joint.outcome, basic.outcome);
  assert.equal(basic.sensitivity, "+1.2100 bp · sign changed");
  const scale = axis([row]);
  assert.equal(scale.limit, 4);
  assert.equal(scale.position(0), "50%");
  assert.equal(scale.position(row.mean_daily_excess), "62.5%");
});

test("A constant trial retains its mean and has no invented interval or p value", () => {
  const flat = {
    mean_daily_excess:0, basic_ci:null, simultaneous_ci:null, p_one_sided:null,
    p_holm:null, status:"NO_VARIATION", change_from_previous:null, sign_reversal:null
  };
  const view = describe(flat, "simultaneous_ci");
  assert.equal(view.mean, "0.000 bp");
  assert.equal(view.sensitivity, "First setting");
  assert.equal(view.interval, "Unavailable");
  assert.equal(view.holm, "Unavailable");
  assert.match(view.outcome, /withheld/);
  assert.equal(axis([flat]).position(0), "50%");
});

test("Percentage point differences keep direction and suppress negative zero", () => {
  assert.equal(points(.0123), "+1.23 pp");
  assert.equal(points(-.0123), "−1.23 pp");
  assert.equal(points(-1e-14), "0.00 pp");
});
