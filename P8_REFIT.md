# P8.3 · Refit uncertainty on synthetic paths

How much do the allocations change when we draw a different history? How much
does that change net returns on the same simulated path?

```sh
uv run --locked --offline python -m quantlab.walk_refit --draws 199 --block 21 --seed 54 --cost base --delay 0
```

The command uses the [stress dashboard](STRESS.md) synthetic panel, two
optimizers, two benchmarks and cost profiles. It takes no market inputs and
writes a JSON report to standard output. Choose `free`, `base` or `wide` and
an extra delay of 0 or 2 sessions after entry. Draws range from 20 to 10,000.
Use small runs to check the workflow. Quantile estimates vary across seeds.
Repeat with `--block 5` and `--block 42` to inspect block length sensitivity.

## How to read the report

1. Select `trials.parity` or `trials.minimum`. The `mean_target_distance` in each
   draw averages the eight one-way reallocations relative to the original
   targets, measured as half the sum of absolute weight changes.
2. Under `benchmarks`, choose `equal` or `passive` (80% SPY and 20% BIL).
   The `observed_*` fields describe the original synthetic path.
   Compare `refit` with `frozen`. Both replay every sampled path with the
   same benchmark. Frozen reuses the original eight scheduled targets.
   It still rebalances and incurs costs based on the new holdings.
3. Read `refit_minus_frozen` for the change attributable to replacing those
   targets, including the effect on trading charges. We take the paired
   difference on each path before computing percentiles. The frozen schedule
   is a diagnostic control for the target change.

All gaps are fractions. Multiply `mean_daily_excess` by 10,000 for basis
points per day. It averages daily simple net return differences using
pre-trade balances, including entry fees in the first return. Multiply
`net_return_gap` by 100 for percentage points over the whole path. It equals
the ending wealth difference divided by starting cash. `positive_net_gaps`
counts draws with a strictly positive full-path gap.

## Return and drawdown together

Schema 2 reports `drawdown_cushion` as the comparator's worst loss magnitude minus the portfolio's. Positive values mean the portfolio lost less at its own worst point. Each path includes starting cash and fees. A path counts toward `higher_return_and_smaller_loss` only if it has both a strictly positive terminal gap and a strictly positive cushion. Ties count toward neither individual advantage. The two comparisons use the same draw.

The [dashboard](STRESS.md#matched-portfolios) shares 99 histories across six execution settings. The two methods refit once per decision per history. Select the same cost and delay and use `--draws 99 --seed 54 --block 21` to reproduce a row. The command defaults to 199 draws. The export cross-checks original return gaps, mean daily gaps and drawdown cushions against the existing walk-forward paths before displaying the new bands.

## Design and limits

PCG64 samples uniform starting positions with replacement. Each block
contains 1–63 successive return rows with circular wraparound. All three
ETFs use the same indices. We truncate the last block to get 752 moves.
The report identifies the source snapshot and hashes the matrix of starts
in row-major order as little-endian unsigned 64-bit indices.

For each simulated history, both optimizers refit every 63 sessions on the
preceding 252 moves with a 60% cap and 50% shrinkage. The next move ends at
the scheduled fill and is excluded from training. The entry fill precedes
499 scored returns. Subsequent refits can use previously scored observations.
Holdings drift across windows and delayed fills, with no terminal sale.
Any failed fit or incomplete execution stops the report.

The 5th, 50th and 95th percentiles describe simulated variation under this
resampling rule. The same original observation can appear in both training
and testing on a resampled path. Block boundaries break longer dependencies
and can rearrange crisis episodes. These results supply no independent
holdout, confidence level or probability of future success. The separate
[P7 diagnostic](P7_CONFIDENCE.md) resamples daily gaps conditional on
realized fits and uses different statistical assumptions.
