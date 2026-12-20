# P50 · What happens after a missed reset?

Skipping the February 1, 2022 bond reset triggered a new decision to trade on March 1 at each lag. With a one-session delay, annualized growth went from 0.2641 percentage points behind monthly rebalancing under the frozen schedule to 0.0382 points ahead after recalculation. The uninterrupted threshold rule led by 0.1264 points. The March decision recovered only part of the shortfall.

## Scenarios ahead of monthly rebalancing

Fixed uses the [P49](P49_RESET_INFLUENCE.md) schedule. Revised uses the prior close’s actual simulated holdings at every subsequent review. Changed counts paths with any later change. Rejoined counts a later shared reset with the uninterrupted strategy. Shared target weights can leave unequal wealth.

| Basket | Delay in sessions | Tests | Fixed ahead | Revised ahead | Changed | Rejoined |
|---|---:|---:|---:|---:|---:|---:|
| Bonds | 0 | 46 | 37 | 41 | 35 | 45 |
| Bonds | 1 | 46 | 42 | 44 | 34 | 45 |
| Bonds | 5 | 46 | 6 | 2 | 35 | 45 |
| Global | 0 | 71 | 14 | 11 | 51 | 69 |
| Global | 1 | 71 | 15 | 8 | 51 | 69 |
| Global | 5 | 71 | 0 | 0 | 53 | 69 |

At one session, recalculation improved growth over the frozen omission in 16 bond paths and reduced it in 18. Finishing ahead of the monthly control and improving on the frozen omission answer different questions. These 351 overlapping historical paths cannot estimate independent success probabilities.

## Implementation

1. P50.1 forces one missed decision per scored path, retains its earlier history and resumes the inclusive 20% rule at the next monthly review. Exact fractions track drift since the last actual fill.
2. P50.2 independently checks decisions against daily holdings and solves 5 bp trading charges by bisection. Entry stays fixed in 2008. Results cover 2011–2025.
3. P50.3 compares growth and maximum drawdown to the fixed omission. Growth leads use a 10⁻¹⁰ tolerance in fractional units. No changes are allowed after the first shared reset.
4. P50.4 rebuilds the P49 archive and verifies growth extremes and the February 2022 case where applicable against full decimal ledgers.
5. P50.5 reports counts, growth ranges and February results. Local replay at `10a0d5c` matched the receipt and HTML. At af1f535 a separate interval calculation verified all 351 paths, including a fixed-point cost solve. Encrypted recovery verified 43 files across five bundles and reproduced the report. Integration passed 1,975 Python tests across Mac and Pi, 29 JavaScript tests and 225 browser checks.

## Reproduce

Use the P49 result followed by the returned plan and result identifiers.

```sh
umask 077
uv run --offline --locked python -IB -m quantlab explore missed-resets freeze --influence-sha256 "$P49"
uv run --offline --locked python -IB -m quantlab explore missed-resets run --sha256 "$PLAN"
uv run --offline --locked python -IB -m quantlab explore missed-resets replay --sha256 "$RESULT"
```
