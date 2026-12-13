# Independent dividend and split checks

[Snapshot replay](HISTORY.md) · [Provider notes](HISTORICAL_PROVIDERS.md)

Compare one verified price capture with one independently sourced set of corporate actions. Work offline in private folders outside Git and synced locations. Keep the evidence record, the original files it references and the resulting report together. The check reads the files again on each run. It never adds them to a snapshot or edits prices.

```sh
export QL_HOME="$HOME/.quantlab"
uv run --locked --offline python -m quantlab history qualify "$SNAPSHOT" --events "$EVENTS"
uv run --locked --offline python -m quantlab history dashboard "$SNAPSHOT" \
  --out "$PRIVATE_DIR/quality.html" --events "$EVENTS"
```

Qualification exits with code 2 when blocked. The dashboard can still explain the failures. Leaving out `--events` leaves independent verification open.

## Choose one evidence folder

**An EODHD collector receipt** can check a Marilux price capture. Supply a completed [receipt directory](HISTORY.md#input-contracts) with its original response files. The adapter checks hashes, metadata, dates, share terms and USD cash using `unadjustedValue`. A flagged fund stays under review. EODHD cannot independently verify its own prices. A short receipt can expose disagreements in overlapping action records, but leaves the rest of the requested window unverified. A response that contains only prices supplies no action evidence.

**A reviewed issuer record** can check either price feed. Preserve each original issuer document in the folder and record the relevant events in `evidence.json`. The following invented example covers only two return intervals for QQQ. Replace the illustrative URLs, filenames, dates, amounts and hash placeholders with reviewed evidence.

```json
{
  "schema": 1,
  "funds": {
    "QQQ": {
      "dividends": {
        "first": "2024-01-02",
        "through": "2024-01-04",
        "received": "2024-01-04T23:00:00Z",
        "basis": "ex_date_usd_per_new_share",
        "url": "https://www.invesco.com/example/cash",
        "file": "cash.csv",
        "sha256": "<64 lowercase hexadecimal characters>",
        "rows": [{"date": "2024-01-03", "amount": "1.25"}]
      },
      "splits": {
        "first": "2024-01-02",
        "through": "2024-01-04",
        "received": "2024-01-04T23:00:00Z",
        "basis": "new_per_old",
        "url": "https://www.invesco.com/example/shares",
        "file": "shares.pdf",
        "sha256": "<64 lowercase hexadecimal characters>",
        "rows": [{"date": "2024-01-03", "ratio": "2"}]
      }
    }
  }
}
```

| Funds | Accepted issuer hosts including subdomains |
|---|---|
| SPY, BIL | `ssga.com` |
| GLD | `ssga.com`, `spdrgoldshares.com` |
| QQQ | `invesco.com` |
| IWM, EFA, EEM, IEF, TLT | `ishares.com`, `blackrock.com` |
| VNQ | `vanguard.com` |

- For splits, a reviewed notice on [Nasdaq Trader](https://www.nasdaqtrader.com/) also supports the specific announced date. It cannot cover the entire history.
- Give the actual HTTPS source without credentials, query or fragment. Hash the original bytes with `shasum -a 256`. Use local regular files up to 32 MiB. A single issuer document may support several entries.
- Declare inclusive dates **covered by the source**, including periods without payments. Record the actual UTC receipt time after the closing session. A single announcement cannot establish the absence of other events over a longer period.
- Enter ascending, unique XNYS ex-dates. Sum dividends, capital gains and other cash payable to each share on the same ex-date. Use historical USD per post-event share, with no later split adjustments. Omit zero payments. Use quoted, positive fixed-point decimals. A one-for-two reverse split has ratio `"0.5"`.
- Use `"rows": []` only when the document explicitly establishes no events of that kind for the interval. Omit an unknown ledger. Missing dates, partial coverage and unsupported funds cannot earn a pass.

The issuer input is a **reviewed transcription**. The software checks provenance fields and hashes but cannot authenticate a download, read arbitrary PDFs or establish a transcription's completeness. Compare the rows with the originals before relying on them. An issuer document previously attached at import remains independent of the price provider. Reusing it supplies only one issuer witness. The verifier rejects issuer documents byte-identical to the provider's input files.

## Reading the report

The `independent_events` section records the SHA-256 of the supplied evidence record, the hash and date range of each ledger, and per-fund outcomes. All ten ETFs need both ledgers over every return interval. The opening close is the starting valuation. Its own ex-date falls outside the first return.

1. Compare native and independent actions on their covered dates. Flag missing, extra or unequal amounts and ratios at exact decimal precision, including differences below the price tolerance. A Marilux pair without native actions can still be checked using complete independent ledgers.
2. Reconstruct every consecutive return and backward factor using those independent events and the [same price checks](HISTORY.md#reading-the-checks). The 1 bp thresholds apply separately. A convention diagnostic can explain a discrepancy but leaves it flagged. Cash is never added a second time to an adjusted return.
3. Treat `UNVERIFIED` as missing evidence and `REVIEW` as a discrepancy requiring investigation. An independent split ledger may support volume diagnostics while cash remains unresolved. The `splits_verified` field indicates complete split evidence without a secondary review flag or known native split disagreement. The separate price and volume checks still apply.

A passing action report covers these data checks only. Research authorization remains a separate decision.
