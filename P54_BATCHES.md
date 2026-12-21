# P54 · Reusable ETF batches

[Studio guide](P15_WORKSPACE.md#compare-a-batch) · [Roadmap](ROADMAP.md#next-milestones)

A batch freezes a versioned question and all variants before scoring on one retained input bundle. It shares benchmark marks during execution. An identical interrupted run reuses completed receipts when the plan, pin and code match. Submit the same settings against the same source to resume. Reopening a completed batch recomputes each comparison without relying on the resume cache. Keep the private library’s `batches`, `runs` and `pins` directories together.

## Exploratory checks

From the December 31, 2015 close through December 31, 2025, compare an initial 80% equity ETF and 20% BIL allocation left to drift with monthly and quarterly resets. Each case starts with $10,000. Costs are modeled per dollar traded. The pairs come from existing research pins with previously examined periods.

| Equity ETF | Fee | Hold CAGR / max loss | Monthly | Quarterly | Run / replay seconds |
|---|---:|---:|---:|---:|---:|
| QQQ | 5 bp | 17.395% / 32.797% | 16.092% / 28.772% | 16.181% / 28.711% | 3.12 / 2.09 |
| SPY | 5 bp | 13.024% / 29.372% | 12.291% / 27.339% | 12.349% / 27.118% | 3.43 / 2.19 |
| SPY | 15 bp | 13.013% / 29.372% | 12.264% / 27.340% | 12.327% / 27.118% | 3.42 / 2.22 |

Quarterly resets produced slightly higher growth and smaller losses than monthly resets in these samples. Both schedules surrendered growth relative to holding. Rebalancing also changed exposure. These related trials on surviving ETFs cannot establish a general timing advantage.

All six variants matched standalone P17 receipts. QQQ hold and quarterly ledgers matched P16 exactly. The second panel and higher fee required zero code edits. Timings measure local studio calls excluding preview, independent checks outside the calls and backup waits. Hands-on owner time was not measured. Synthetic tests also covered a missing session, stale catalog, corrupt evidence and interrupted execution. The original P53 global basket exceeds the studio limit.

## Verify encrypted recovery

Retain the original batch ID and SHA-256 of the downloaded HTML privately. After the standard research backup covers the default studio library, run from the original clean checkout with the locked environment.

```sh
uv run --offline --locked python -IB collector/backup/audit_batch.py --sha256 "$BATCH" --report-sha256 "$REPORT"
```

The verifier retrieves the plan and manifest by hash, restores the named pin and receipts in temporary storage, replays without the live dataset and checks the regenerated HTML against the retained digest. All three reports matched from one encrypted snapshot at `5b7a9a7`. At 73e164f all three restored batches also passed independent daily reconstruction from closes, splits and distributions. Full verification passed 2,019 Python tests across Mac and Pi, 29 JavaScript tests and 249 Chrome checks. P54 merged and was pushed to main.
