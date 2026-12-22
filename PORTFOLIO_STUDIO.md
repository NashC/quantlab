# Portfolio studio

Launch from a clean research checkout with `quantlab explore studio --open-browser`. The [existing launch guide](P59_P60.md) covers retained bundles. This workflow is local and retrospective.

## From archive to experiment

1. Screen the dates of interest in ETF backtesting. Search the US ETF catalog, filter by venue, currency or exclusion reason and shortlist 2–11 candidates. A change of screen dates clears the shortlist.
2. Choose **Open selection in strategy editor** or enter holdings under **Compare ETF rotation**. Only tickers transfer. Review the year range and specify which funds count as equities. Initially every imported ticker counts toward the cap. BIL is reserved separately.
3. Select all funds to remove the effect of ranking, or choose the top group by trailing total return. Sizing uses equal weights, inverse volatility or equal risk contributions with 20% covariance shrinkage toward the diagonal. Apply the equity limit after sizing. Excess goes to BIL. Orders use the previous completed close and fill at the next close. Holdings drift between fills.
4. Choose **Check dataset** for an individual study or **Preview sweep** for a custom grid. Both check the requested dates and warm-up before scoring. The coverage screen alone never qualifies a study.
5. For the roadmap rehearsal, choose **One setting**, AGG, EEM, EFA, GLD, SPY and TLT, 2011–2025, top three, quarterly, 252 sessions, 70% on EEM, EFA and SPY together and 5 bp. The original three-method sweep varied selection and sizing. Including rolling minimum variance now gives eight trials. The older fixed six-case batch varies lookback and frequency instead.
6. **Freeze and run** saves the grid. Keep the sweep ID. **Pause after trial** finishes the active calculation. Paste the ID into **Open or resume** after reopening the page. Previously saved trials are checksum checked. Pending trials require the original clean revision. Failed calculations remain visible. To change settings, freeze a new grid. Do not treat a selected winner as an independent test.

## Understand results

- **Replay this trial** recalculates a single saved case from its pin. **Explain single result** shows reconciled gains, fees, net contributions, variance shares and losses during the portfolio's worst drawdown. Negative variance shares offset risk. The calculation applies to the strategy account.
- The frontier uses all eligible funds, regardless of ranking. It estimates annualized arithmetic means and volatility from the trailing window ending before the first fill. The first row minimizes long-only variance subject to the equity cap. BIL enters when every fund is classified as equity and the cap forces a residual. These estimates exclude costs and provide no evidence of subsequent optimizer performance.
- The grid is limited to 2–144 trials on a single pin. Each successful trial appears in the experiment library. Sweep IDs and result IDs serve different purposes. Keep both for reproducibility. Automatic qualification outside US ETFs, cross-panel sweeps and unseen evaluation remain future work.

## Rolling portfolio research

Choose **All funds** and **Rolling minimum variance** for a chronological comparison. Each fill uses a fresh estimate from the prior 63, 126 or 252 daily returns, ending before that fill. Only long positions are allowed. Each sample covariance shrinks 20% toward its diagonal. The equity cap is enforced in the optimization. If all selected funds are equities, BIL receives the required residual. Otherwise the eligible funds absorb the full allocation. Unstable cases can fail. The historical frontier remains a separate snapshot at entry.

Use **Defensive overlay** to test a rule after sizing. The signal simulates today's base weights held constant over the completed lookback, including BIL. The trend filter holds only BIL at or below the moving average. Volatility targeting scales the risky holdings down when annualized sample volatility exceeds the target. BIL earns its own return, so realized volatility may differ from the target. The two controls remain unchanged.

A sweep can vary selection, sizing, window, frequency and overlay together. The volatility case defaults to 10% when comparing overlays unless an explicit target is selected. The paired interval uses daily net portfolio return minus equal reset, including entry, annualized arithmetically. It estimates long-run variance with Bartlett weights through lag 21 and uses a two-sided normal critical value adjusted for the full planned grid, including failed cases. The interval is approximate and conditional on this grid. It does not correct for earlier searches or establish out-of-sample performance. Identical controls have zero spread by construction.

See [global coverage](GLOBAL_STUDIO.md) for the separate, read-only inventory.

## Evaluating a frozen sweep

Open the experiment library for a chart of annualized growth and maximum drawdown. Use the matched input group and case selectors to view overlapping points and compare with reset and hold. The chart reads saved summaries. Replay verifies a particular result.

To evaluate a completed quarterly sweep with at least six calendar years, paste its ID under **Saved sweep ID** and choose **Evaluate saved sweep**. Every trial must have completed. The studio replays all trials before choosing the rule with the highest net growth over the previous five full years each January. Ties follow the original grid order. Switching and fees flow through one continuous account. This is a historical selection simulation. The 2011–2025 panel is already known, so an independent prospective test still requires a frozen rule and fresh observations.

The [Toronto pilot](INTERNATIONAL_PILOT.md) checks CAD history separately. Foreign trading and FX conversion remain unavailable.

## Portfolio lab

Select **Run in background after freezing** before freezing a preview, or paste a frozen ID and select **Run saved sweep in background**. Save that ID. One background worker per server rechecks existing receipts and runs missing trials. Check progress from another tab on the same server. Pausing takes effect after a trial. A stopped server loses its in-memory status. Resume with the ID on the original clean revision. Failed trials count toward progress and block walk-forward selection.

Analyze a saved single portfolio to compare two frontier allocations. The chart uses estimates from the training window. The allocation shift shows half the absolute weight differences, before fees and drift. The stress report uses actual closing holdings for illustrative shocks, plus complete historical windows from the replayed ledger. It shows recoveries observed after each trough through the end of the simulation. These scenarios have no assigned probability.

See [Toronto CAD rehearsal](CAD_STUDIO.md) for the separate synthetic ledger.

## Trading sensitivity and private holdings

Replay a single result and choose **Explain single result**, then **Test fees and execution delays**. The fee table replays all three accounts at zero, 5, 10 and 25 basis points plus the saved fee. Net wealth drag includes the compounding effect of fees. A separate table uses the original fee and delays every target by zero, one or three trading sessions. Unfilled initial capital earns zero. Orders beyond the horizon expire. These are retrospective tests with unchanged signals.

Enter current USD market values under **Private holdings comparison**. Use Other for assets outside the panel. Drift is half the sum of absolute weight differences from the final historical portfolio, including cash and non-panel assets. The comparison uses the displayed historical date. The browser clears inputs when the result changes or you leave the page.

## Portfolio evidence

Enter a completed sweep ID. **Review all trial statistics** shows each net daily comparison against the matching reset control. The displayed 95% intervals use Bonferroni adjustment. Holm-adjusted two-sided p-values account for all planned trials, including repeated wealth paths and failures. The adjustment cannot correct for searches across other sweeps. No usable variance means no p-value.

**Compare training windows** uses 3, 5 and 7 years of training on the same test dates. Six or seven full years of quarterly history support only the first two lengths. Every trial must have succeeded. These retrospective comparisons are separate from the original five-year saved evaluation.

The private holdings panel applies the same shocks as the saved portfolio. When Other has a balance, the dollar estimate covers named holdings only. The browser withholds whole-portfolio returns and gaps until every holding is covered.

## Comparing a saved portfolio

Choose **Explain single result** after replaying one portfolio. The comparison controls reuse its pinned universe. New comparisons leave the original study unchanged.

- **Check available history** tests candidate start years from 2011 through the saved end year. It checks the full warm-up window for each candidate without scoring returns.
- **Rolling comparisons** counts wins, ties and losses versus both controls over complete 12-, 36- and 60-month windows. Overlapping windows share observations.
- **Combine fees and delays** crosses 0, saved and 25 bp with 0, 1 and 3 extra sessions, retaining the same targets. Duplicate fee levels appear once.
- **Custom benchmark** takes target percentages totaling 100, including BIL. The benchmark resets at the saved fill dates and respects the saved equity cap. Targets go to the local server. Private holdings remain separate and stay in the browser.
