# P46 · How much trading would two quote windows cover?

January 2 and July 1, 2025 cover 54 ETF dates and 160 of 8,349 orders. They test winter and summer clocks. Two dates cannot establish typical spreads. The original run supplied no pages and made no network requests.

| P45 account | Orders on both dates combined | Share of gross dollars | Share from 2016 onward |
|---|---:|---:|---:|
| Bond monthly | 20 | 2.70% | 73.77% |
| Bond 20% threshold | 20 | 5.54% | 81.56% |
| Quarterly 80% AGG | 4 | 4.76% | 77.00% |
| Quarterly equal 80% | 20 | 4.14% | 70.07% |
| Quarterly equal 70% | 20 | 4.20% | 70.50% |
| Global monthly | 38 | 1.74% | 70.92% |
| Global 20% threshold | 38 | 3.69% | 70.42% |

Each denominator sums absolute trade dollars within one account over 2011–2025. Exact fraction checks independently reproduced all three dollar totals per portfolio. The 2016 column describes potential reach by date alone.

## Workflow

1. P46.1 freezes two [Alpaca historical quote](https://docs.alpaca.markets/us/reference/stockquotes-1) queries for 27 symbols. The inclusive end is one nanosecond before close. Check [account rights](ALPACA.md) and [source constraints](P45_SOURCES.md) before acquisition.
2. P46.2 checks both page chains including continuation tokens and terminal null. Each query allows up to 100 pages of 10,000 events. Captured requests cannot authenticate the provider.
3. P46.3 orders events at nanosecond precision. The final event in the last minute must be unique with condition list `["R"]`, positive integer sizes and positive uncrossed prices. This provisional filter needs feed-specific review. An invalid last event disqualifies the observation.
4. P46.4 measures order counts, absolute dollars and matched dollar weighted half spreads. Returns remain unchanged.
5. P46.5 renders a private offline report. Replay reads the P45 receipt by digest. Full ledger reconstruction belongs to the [P45 recovery check](P45_QUOTE_PLAN.md).

## Reproduce

```sh
umask 077
uv run --offline --locked python -IB -m quantlab explore quote-pilot freeze --quote-plan-sha256 "$P45"
uv run --offline --locked python -IB -m quantlab explore quote-pilot run --sha256 "$PLAN"
uv run --offline --locked python -IB -m quantlab explore quote-pilot replay --sha256 "$RESULT"
```

Use `--pages "$FILE"` on run only when private retention and backup are permitted. It stores the input in the research library. Supply private UTF-8 JSON up to 32 MiB keyed by both ISO dates. Each value is an ordered array of objects with `request` equal to the frozen parameters plus any required `page_token`, and `response` containing `quotes` by ticker and `next_page_token`. Exclude credentials and headers. See the [synthetic example](tests/test_explore_quote_pilot.py).

Local replay at `49ca815` reproduced the receipt and HTML. Encrypted recovery and integration passed at `18fb063`. Recovery verified 37 files, five input bundles, seven portfolio ledgers, the saved CSV and the rebuilt report. Exact fraction checks covered the archived dollar totals. Weighted spreads were tested with synthetic quotes only. Exploratory only.
