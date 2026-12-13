# Offline research lab

Generate a single HTML file with a synced Python environment.

```sh
uv run --locked --offline python -m quantlab dashboard --lab
```

Open the printed URL in a browser. To keep a copy, append `--out ~/Downloads/quantlab-lab.html` with a new filename. The page works offline. No archive, API key or database is required. Use the arrow keys on the tabs or select one by touch. Reload to reset all four views.

## Explore a portfolio

1. In **Optimizer**, compare the default risk parity portfolio with minimum variance and equal weight. Try lifting the 60% cap to 100%. Compare each holding’s capital weight to its contribution to variance. A binding constraint can keep the solver from reaching equal risk contributions. Set shrinkage to 100% and compare the fitted and sample shares. Equal contributions under the fitted model can become unequal when measured using the original correlations.
2. Select **Simulate risk**. Compare the frequency of finishing below entry with the frequency of ending below a prior peak. A path can finish above its starting value and still be in a drawdown. Switch the model and the drawdown threshold. The equal-weight comparison uses the same draws as the selection. Read the **Lower** row and **Smaller loss** column to count the paths where drawdown protection came with lower total return. The median gaps use differences calculated separately on each path.
3. In **Macro**, change the decision date from February 14 to 15 to 16. The inflation change comes from the base year. A missing commercial paper rate breaks the spread series until a revision fills it. Open the history table to see the older gap that stays missing. The input vintage tracks the newest input used for that row, including changes to a prior-year base. An open circle marks a previous observation when a reported value changes.
4. In **Statistics**, switch between simultaneous and pointwise intervals. The interval changes while the one-sided tests and Holm adjustment stay fixed. An excess-return test cannot establish drawdown protection. The holding-period comparison shows total return and drawdown differences separately. **Load in optimizer** replaces the optimizer settings with the selected statistical portfolio. Editing those settings leaves the statistical comparison fixed.

## What stays fixed

- The [optimizer](ALLOCATION.md) fits SPY, IEF and BIL labels to 500 invented return intervals from January 2022 through December 2023. Common floors of 0% or 10%, caps of 40%, 60% or 100%, three shrinkage settings and three methods give 54 combinations. The page precomputes each solution in Python. Shrinkage acts on off-diagonal covariances.
- Each distinct portfolio gets [two scenario models](RISK_SIMULATION.md) with 1,000 buy-and-hold paths of 251 sessions, zero fees and seed 52. The circular bootstrap uses 21-session blocks. Each chart compares the same quantiles for both portfolios. Reported frequencies use all paths. Recovery-time medians condition on recovery and open-loss ages condition on ending below a peak.
- [Macro](MACRO.md) reconstructs invented releases through the prior Chicago date at three decision times. These observations do not enter the optimizer or return tests.
- [Statistics](STATISTICAL_VALIDATION.md) uses the [fixed walk-forward example](RESEARCH_DEMO.md). It evaluates risk parity with a 0% floor, 60% cap and 0%, 50% or 100% shrinkage against equal weight in 2024. Editing optimizer settings cannot add trials or change this family. The dashboard does not select a winner.

The export uses synthetic inputs only. It cannot qualify historical data, record a study decision or release an evaluation. The price snapshot hash appears under **Data and scope**.

## Verification

The Python tests rebuild covariance contributions from price ratios, check the Gaussian calibration, reconstruct both sets of portfolio paths using direct multiplication, and recompute paired confidence intervals by gathering the full sampled dates. Separate tests exercise late revisions and missing data. The [offline Chrome suite](tests/browser/README.md) checks the linked views, keyboard navigation, touch, small screens and both themes.
