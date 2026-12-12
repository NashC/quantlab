# Synthetic accounting reference

`accounting-bars.csv` contains invented daily prices and volumes. `accounting-case.toml` supplies their two scheduled decisions, known corporate actions and expected values. The CSV represents the price fields of the normalized input. The fixture loader attaches synthetic source references and receipt timestamps when building a `ValidatedDataset`.

Use the supplied targets for this accounting test. The eight sessions are sufficient to check cash, distributions, splits and the fill boundary. The acceptance tests build a separate 200-session warm-up for the actual signal.

With 5 basis points charged per traded dollar, $100.05 buys $100 of SPY at the first fill. A $2 distribution reduces the raw close from $100 to $98. A 1-for-2 reverse split then changes it to $196. The adjusted close stays $196 throughout, so the marked value remains $100.

Selling SPY costs $0.05 and leaves $99.95. Buying BIL costs 0.0005 times the amount invested, so $99.95 ÷ 1.0005 buys $99.900049975… of exposure. BIL jumps from $100 to $110 before the switch. The account earns the change from $110 to $112.20 after the switch, finishing at **$101.898051** to six decimals.

The passive alternatives share the first fill and the final mark. The SPY-only path ends at $100 × 190 ÷ 196 = **$96.938776**. The 80/20 path ends at $80 × 190 ÷ 196 + $20 × 112.20 ÷ 100 = **$99.991020**.

The acceptance tests assert these outcomes against the evaluator and replay its archived output.
