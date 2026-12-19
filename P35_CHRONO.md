# P35 · Did annual switching help?

This retrospective study uses previously inspected history and the same candidates as [P34](P34_BLEND.md). The selection rule uses earlier data at each decision. The researcher already knew full-period performance.

| Workstream | Design |
|---|---|
| P35.1 | Each January from 2011 through 2025 select the highest compounded net return over the previous three complete calendar years. Exact ties favor the shortest lookback. |
| P35.2 | Start the adaptive account in the blend in 2008. Switch horizons at January resets and use monthly targets thereafter. Keep actual holdings across switches so fees reflect trading. |
| P35.3 | Score from the final 2010 close through 2025 and link five nonoverlapping three-year windows. Each window begins at the preceding close with its own running peak. |
| P35.4 | Rebuild P34 and match 15 fixed ledger hashes. Recompute choices separately under 5 bp, 15 bp and delayed 5 bp execution. |
| P35.5 | Review annual selections, training scores, growth, drawdowns and cumulative turnover in the offline dashboard. |

## Annualized growth and maximum loss

| Execution | Annual switch | Fixed blend | Fixed 126 | Diversified |
|---|---:|---:|---:|---:|
| Monthly 5 bp | 7.14% / 15.06% | 5.79% / 14.64% | 6.89% / 16.85% | 5.10% / 17.47% |
| Monthly 15 bp | 6.64% / 15.87% | 5.38% / 14.98% | 6.37% / 16.92% | 5.07% / 17.47% |
| One close later, 5 bp | 6.99% / 16.77% | 5.90% / 14.25% | 7.01% / 16.40% | 5.06% / 17.47% |

Annual switching selected 126 sessions in nine of fifteen baseline years. It grew faster than the blend in 2011–13, 2014–16 and 2023–25 but had a larger full-period drawdown. Its advantage over fixed 126 was sensitive to execution. Neither the small number of windows nor the reused archive supports selecting a live rule.

## Reproduce

Use the private P34 library in a clean checkout. Set P34 to the blend digest and PLAN and RESULT to the successive output digests.

```sh
umask 077
uv run --offline --locked python -IB -m quantlab explore chrono freeze --blend-sha256 "$P34"
uv run --offline --locked python -IB -m quantlab explore chrono run --sha256 "$PLAN"
uv run --offline --locked python -IB -m quantlab explore chrono replay --sha256 "$RESULT"
```

Local replay reproduced the result and HTML. Encrypted recovery and full integration passed. Follow the P32 recovery procedure with `--chrono`, P35 result and HTML digests, and a new private proof path.
