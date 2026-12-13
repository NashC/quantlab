# Statistical validation for a parameter grid

Run `uv run --locked --offline python -m quantlab.statistical_validation demo` for four invented series. The [integrated example](RESEARCH_DEMO.md) uses a dated calibration window and evaluates all variants on a later synthetic panel.

Use `quantlab.statistical_validation.validate_grid(sessions, benchmark, variants, block=21, draws=4999, seed=54, alpha=0.05)`. Pass the complete expected calendar as ascending ISO session strings. The benchmark and each variant map exactly those dates to net daily simple return fractions including costs. Map numeric parameter levels to the individual variant series. Use one common benchmark and horizon fixed before comparing results. The tool checks alignment against the supplied calendar. The caller must verify that this calendar includes every expected session.

The estimate is the arithmetic mean of daily differences from the benchmark. Each row reports the signed change from the preceding grid point and whether the estimate changed sign. These are descriptive sensitivity checks. The tool does not pick a winning parameter.

- Sample circular blocks with replacement, preserving pairs and dependence across all settings. Trim the final block to the original length. A 21-session block is a modeling choice. At least 30 sessions and ten block lengths are required. This minimum does not establish adequate power.
- The pointwise basic interval subtracts the upper and lower quantiles of the centered bootstrap mean from the estimate. Intervals have nominal coverage of 1 minus alpha per trial. They do not provide simultaneous family coverage.
- For the one-sided null of nonpositive mean excess, compare centered bootstrap estimates against the observed mean. Count ties and add one to numerator and denominator. Apply Holm's step-down correction to the whole family. Report the smallest achievable first adjusted probability given the simulation count. A column with no measurable bootstrap variation stays in the family with an internal probability of one and gets no inference.
- The approximations assume sufficiently stable short-range dependence. Major structural breaks, tail events and small samples can defeat them. Document sensitivity to block length. Record every attempted variant and stop rules in advance. Omitting failed trials invalidates the family correction. Do not use a positive result as independent confirmation after tuning on the same returns.

The report includes a hash over normalized inputs and the simulation settings for replay. It does not authorize scoring or replace any frozen drawdown or growth criterion.

## Simultaneous inference

Schema 2 reports both the pointwise `basic_ci` and an approximate family-wide `simultaneous_ci`. For each paired resample, take the largest absolute centered mean error over all estimable variants. The upper empirical quantile at one minus alpha, rounded up to an observed order statistic, supplies the common radius around each estimate. Using the same block indices across variants preserves their dependence. This unscaled band can be wide when one strategy is much more volatile than the others. It concerns two-sided estimation across this grid. The Holm tests address one-sided hypotheses separately.

`holm_resolution_sufficient` is false when even the smallest possible simulated probability would miss the first Holm threshold. Increasing the number of draws improves resolution but cannot increase the number of historical observations. Columns without variation get no band. Decimal return inputs are accepted and converted to double precision for simulation.
