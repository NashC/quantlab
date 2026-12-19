# P33 · Do downside differences persist under longer blocks?

This exploratory comparison retains [P32](P32_DOWNSIDE.md) monthly trading, 5 bp costs, 2008–2025 dates and the same 21 accounts. No new data requests or portfolio selection.

| Workstream | Method |
|---|---|
| P33.1 · Block length | Sample 2,000 circular histories at each of 63, 126 and 252 sessions. Reset seed 3201 per length. Pair draws within a length only. Include entry once. |
| P33.2 · Paired loss | Subtract each strategy’s loss from its control’s on the same draw. Report positive and tied shares, 5th, 50th and 95th percentiles and mean relief on the control’s 100 worst draws. Share cutoff weight equally across ties. |
| P33.3 · Severe losses | Average each account’s own 100 largest losses. Compute the standard error of the 30% frequency as the square root of p(1−p)/2000. This measures simulation noise only. |
| P33.4 · Reproduction | Regenerate the entire P32 result from the original inputs. Require identical 126-session quantiles and threshold counts for all accounts. |
| P33.5 · Dashboard | Expand each length for 21 severity rows and 18 paired comparisons. Match the two SPY rules to 60% SPY and 40% BIL and relative momentum to the diversified control. Also compare with the nine hindsight exposure matches. |

## Share of simulated histories with a maximum loss of at least 30%

| Portfolio | 63 sessions | 126 sessions | 252 sessions |
|---|---:|---:|---:|
| SPY/BIL 60/40 | 25.90% | 32.85% | 56.20% |
| Diversified control | 20.20% | 25.15% | 24.95% |
| Trend 126 | 32.05% | 30.50% | 24.85% |
| Volatility 63 | 13.05% | 11.20% | 8.40% |
| Relative momentum 105 | 5.80% | 7.80% | 6.65% |
| Relative momentum 126 | 2.80% | 3.70% | 1.35% |
| Relative momentum 147 | 18.85% | 22.20% | 22.85% |

The 126-session relative rule had smaller losses than the diversified control in 82.75%–86.05% of paired draws. That range fell to 55.65%–61.35% for 147 sessions. The study reuses observed returns of surviving funds and never refits signals. These conditional frequencies cannot establish future risk or resolve the effect of prior strategy searches.

## Reproduce

Use a clean checkout and the original private library. P32 is the downside result digest. PLAN and RESULT are the successive output digests.

```sh
umask 077
uv run --offline --locked python -IB -m quantlab explore tails freeze --downside-sha256 "$P32"
uv run --offline --locked python -IB -m quantlab explore tails run --sha256 "$PLAN"
uv run --offline --locked python -IB -m quantlab explore tails replay --sha256 "$RESULT"
```

Keep the upstream files, P33 plan, receipt and dashboard together. Local replay passed. Encrypted recovery and full integration passed. Use the P32 recovery command with `--tails` replacing `--downside`, the P33 result and saved HTML digests and a fresh output path.
