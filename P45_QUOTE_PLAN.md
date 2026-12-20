# P45 · Which historical quotes do the portfolios need?

The seven accounts generated 8,349 modeled orders across 27 ETFs and 180 sessions from 2011 through 2025. They share 4,860 unique ETF and date pairs. The original run supplied no quotes. All spreads remain unknown.

| Work | Evidence |
|---|---|
| P45.1 | [Compare sources](P45_SOURCES.md) for consolidated quotes, timestamps, access and storage. |
| P45.2 | Reconcile signed orders to daily holdings and gross trades. Deduplicate requests by symbol and scheduled XNYS close, retaining separate orders privately. |
| P45.3 | Select the latest supplied quote in the last 60 seconds strictly before the close. Never carry observations forward. Report matched orders, gross dollar coverage and matched dollar weighted half spread in bp, computed as 10,000 times (ask − bid) / (ask + bid). |
| P45.4 | Replay P44 and match its five bond ledgers at 5 bp (3,580 orders). Rebuild P41 monthly and 20% threshold country and real asset ledgers at 5 bp (3,420 and 1,349 orders). |
| P45.5 | Produce an offline coverage report and private CSV containing only symbol, session and scheduled UTC close. |

The [Alpaca historical range](https://docs.alpaca.markets/us/docs/about-market-data-api) could cover 3,240 pairs from 2016 onward. The earlier 1,620 include both P44 volume peaks. Confirm SIP access and private retention and replay rights before testing January 2 and July 1, 2025. Check all pages, event ordering, quote conditions and timestamp precision before normalization. The importer expects prevalidated samples and cannot establish feed completeness. A spread cannot establish an auction fill or change the backtest.

## Reproduce

Use the private P44 result identifier. Pass each returned digest to the following command. A separate freeze can add `--quotes "$CSV"` using the [P44 sample format](P44_LIQUIDITY.md) extended to the 27 ETFs. Only supply evidence permitted for private retention.

```sh
umask 077
uv run --offline --locked python -IB -m quantlab explore quote-plan freeze --liquidity-sha256 "$P44"
uv run --offline --locked python -IB -m quantlab explore quote-plan run --sha256 "$PLAN"
uv run --offline --locked python -IB -m quantlab explore quote-plan replay --sha256 "$RESULT"
```

Local replay at `5272436` reproduced the receipt, HTML and CSV. At `35c3278` encrypted recovery verified 35 files, five input bundles, seven ledgers and identical HTML and CSV. Full integration passed. Independent checks rebuilt signed orders from holdings and verified gross and matched totals. A synthetic 2 bp pilot matched 160 orders on the two selected dates. Exploratory only.
