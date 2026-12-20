# P49 · How much does one reset matter?

At one session of delay, restoring the October 2024 bond decision in place of September reduced the annualized growth advantage over monthly rebalancing from 0.1264 to 0.0590 percentage points. The shift contributed 98.46 cumulative log basis points over the full history. Holdings before costs contributed 96.01 and lower relative costs contributed 2.45. The effect persisted until January 2025.

Skipping February 1, 2022 alone took the same growth gap to −0.264 points. This was the most influential adverse omission at all three bond delays. It was identified after inspecting all dates. [P50](P50_MISSED_RESETS.md) measures what happens when later decisions respond to the missed reset.

## One omitted decision at a time

Gaps are annualized percentage points against monthly resets at the same lag. Ahead counts gaps above 10⁻⁸ percentage points. All 351 scenarios overlap in time and do not represent independent trials.

| Basket | Lag in sessions | Original gap | Ahead after omission | Lowest gap | Highest gap |
|---|---:|---:|---:|---:|---:|
| Bonds | 0 | +0.062 | 37/46 | −0.331 | +0.177 |
| Bonds | 1 | +0.126 | 42/46 | −0.264 | +0.251 |
| Bonds | 5 | −0.072 | 6/46 | −0.478 | +0.088 |
| Global | 0 | −0.083 | 14/71 | −0.268 | +0.138 |
| Global | 1 | −0.088 | 15/71 | −0.295 | +0.132 |
| Global | 5 | −0.426 | 0/71 | −0.591 | −0.149 |

## Design and verification

1. P49.1 groups changed decisions between shared resets. Each scenario reverts one group to the P47 schedule while retaining the P48 warmup. The global five-session changes form two episodes. Their net effects were +234.96 and −202.12 cumulative log basis points.
2. P49.2 skips each 2011–2025 reset individually, retaining old holdings and paying no fee on the skipped date. Later decisions stay fixed. Accounts start in 2008 with $10,000 and charge 5 bp per dollar traded.
3. P49.3 separates pre-cost and cost contributions to relative log returns. Monthly totals reconcile to relative wealth. These cumulative effects have different units from annualized growth gaps.
4. P49.4 replays [P48](P48_THRESHOLD_FEEDBACK.md) and checks the best and worst growth omissions per case with full decimal ledgers and independent fee calculations. The other omission paths use vectorized floating point calculations.
5. P49.5 reports all six ranges and three episodes offline. Run and replay at `fb0886e` matched the result and HTML digests. At `4a667d6`, encrypted recovery and full integration passed. The audit reconstructed all 351 omission paths with an independent bisection solver and reconciled three episodes to relative wealth.

## Reproduce

Use the P48 receipt followed by the returned plan and result identifiers.

```sh
umask 077
uv run --offline --locked python -IB -m quantlab explore reset-influence freeze --feedback-sha256 "$P48"
uv run --offline --locked python -IB -m quantlab explore reset-influence run --sha256 "$PLAN"
uv run --offline --locked python -IB -m quantlab explore reset-influence replay --sha256 "$RESULT"
```
