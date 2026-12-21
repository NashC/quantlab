# Portfolio studio

Launch from a clean research checkout with `quantlab explore studio --open-browser`. The [existing launch guide](P59_P60.md) covers retained bundles. This workflow is local and retrospective.

## From archive to experiment

1. Screen the dates of interest in ETF backtesting. Search the US ETF catalog, filter by venue, currency or exclusion reason and shortlist 2–11 candidates. A change of screen dates clears the shortlist.
2. Choose **Open selection in strategy editor** or enter holdings under **Compare ETF rotation**. Only tickers transfer. Review the year range and specify which funds count as equities. Initially every imported ticker counts toward the cap. BIL is reserved separately.
3. Select all funds to remove the effect of ranking, or choose the top group by trailing total return. Sizing uses equal weights, inverse volatility or equal risk contributions with 20% covariance shrinkage toward the diagonal. Apply the equity limit after sizing. Excess goes to BIL. Orders use the previous completed close and fill at the next close. Holdings drift between fills.
4. Choose **Check dataset** for an individual study or **Preview sweep** for a custom grid. Both check the requested dates and warm-up before scoring. The coverage screen alone never qualifies a study.
5. For the roadmap rehearsal, choose **One setting**, AGG, EEM, EFA, GLD, SPY and TLT, 2011–2025, top three, quarterly, 252 sessions, 70% on EEM, EFA and SPY together and 5 bp. Vary selection and sizing. Preview should show six trials. The older fixed six-case batch varies lookback and frequency instead.
6. **Freeze and run** saves the grid. Keep the sweep ID. **Pause after trial** finishes the active calculation. Paste the ID into **Open or resume** after reopening the page. Previously saved trials are checksum checked. Pending trials require the original clean revision. Failed calculations remain visible. To change settings, freeze a new grid. Do not treat a selected winner as an independent test.

## Understand results

- **Replay this trial** recalculates a single saved case from its pin. **Explain single result** shows reconciled gains, fees, net contributions, variance shares and losses during the portfolio's worst drawdown. Negative variance shares offset risk. The calculation applies to the strategy account.
- The frontier uses all eligible funds, regardless of ranking. It estimates annualized arithmetic means and volatility from the trailing window ending before the first fill. The first row minimizes long-only variance subject to the equity cap. BIL enters when every fund is classified as equity and the cap forces a residual. These estimates exclude costs and provide no evidence of subsequent optimizer performance.
- The grid is limited to 2–36 trials on a single pin. Each successful trial appears in the experiment library. Sweep IDs and result IDs serve different purposes. Keep both for reproducibility. Automatic qualification outside US ETFs, cross-panel sweeps, defensive overlays and walk-forward optimizer evaluation remain future work.
