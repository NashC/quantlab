// Independent expectations for accounting-case.toml. No dashboard or evaluator imports.
// Starting cash $100.05 pays $0.05 on entry. The adjusted SPY price remains
// 196 until the final close, including the distribution and reverse split.
const cash = 100.05;
const switched = 99.95 / 1.0005;                  // Sell $100, then pay for the BIL buy.
const rule = switched * 1.02;                    // Only the 110 → 112.20 move is earned.
const spy = 100 * 190 / 196;
const mix = 80 * 190 / 196 + 20 * 1.122;        // Fixed initial shares, no rebalance.
const entryLoss = 100 / cash - 1;
const flat = Array(5).fill(100);
const belowCash = Array(5).fill(entryLoss);

const accounting = {
  cash,
  dates: ['14','15','16','17','18','21','22'].map(day => '2026-12-' + day),
  held: ['SPY','SPY','SPY','SPY','SPY','BIL','BIL'],
  wealth: [
    [...flat, switched, rule],
    [...flat, 100, spy],
    [...flat, 102, mix]
  ],
  // Signed chart fractions. The mix established a new $102 peak on the 21st.
  losses: [
    [...belowCash, switched / cash - 1, 0],
    [...belowCash, entryLoss, spy / cash - 1],
    [...belowCash, 0, mix / 102 - 1]
  ],
  trades: [
    {session:'2026-12-14', target:'SPY', fees_usd:0.05, traded_usd:100, wealth_after_fees_usd:100},
    {session:'2026-12-21', target:'BIL', fees_usd:100 - switched,
      traded_usd:100 + switched, wealth_after_fees_usd:switched}
  ],
  // Rounded once from the unrounded fractions. Dashboard deltas subtract each
  // benchmark in percentage points. Max drawdown uses the signed chart loss.
  cards: [
    {value:'1.85%', spy:'+4.96 pp', mix:'+1.91 pp'},
    {value:'130.63%', spy:'+206.99 pp', mix:'+133.28 pp'},
    {value:'-0.15%', spy:'+2.96 pp', mix:'+1.82 pp'},
    {value:'13.11%', spy:'-6.73 pp', mix:'-6.82 pp'}
  ]
};

module.exports = {accounting};
