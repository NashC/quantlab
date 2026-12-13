# P10.2 · Pilot payment and split evidence

The offline check replays the hashed EODHD pilot and [issuer documents](HISTORY_EVENTS.md) for SPY, IEF and BIL. It investigates payable dates and share changes for intervals after the opening close through the last session inclusive. It leaves every source and [accounting result](P9_ACCOUNTING.md) intact.

## December 13 review

Across May 30, 2007 through December 11, 2026, 440 of 442 issuer distributions matched EODHD on payable date. Two BIL payments still need a dated issuer correction or an original payment notice. Payment agreement alone does not validate dollar amounts.

The original unadjusted amounts differ on 366 shared ex-dates, including 117 for BIL, 209 for IEF and 40 for SPY. The largest absolute difference is $0.000007 per share. These counts use exact decimal comparisons. A small difference can arise from reporting precision. Neither side has been corrected. Inspect `payments.amount_differences` for both reported amounts and `issuer_only` or `provider_only` for missing ex-dates. Regenerate any earlier actions report before exporting the command center.

| BIL ex-date | State Street record / payable | EODHD record / payable | Workbook context |
|---|---|---|---|
| March 3, 2008 | Feb 5 / Feb 11 | Mar 5 / Mar 11 | The BIL row repeats both dates from the Feb 1 distribution. Nine funds including BIL show the same March anomaly. |
| November 3, 2008 | Nov 5 / Nov 11 | Nov 5 / Nov 12 | Ten funds including BIL show that same issuer record and payable pair. |

The [State Street historical distribution workbook](https://www.ssga.com/library-content/products/fund-data/etfs/us/spdr-etf-historical-distributions.xlsx) supplies these dates. Peer counts use the archived workbook with the same ex-date, record date, payable date and frequency. All peers share one document. Their agreement cannot independently confirm a payment.

[Marilux’s BIL table](https://marilux.dev/en/data/BIL/dividends) shows March 11 and November 12, matching EODHD for both disputed payments. Both original per-share amounts there also match the issuer ledger. This is secondary evidence with uncertain upstream independence. Keep BIL's delayed reinvestment path withheld. Seek contemporaneous announcements for both ex-dates, including the record and payable fields.

## Split coverage

The [BIL Form 8937](https://www.ssga.com/library-content/products/fund-docs/etfs/us/tax-documents/SPDR-Bloomberg-Barclays-1-3-Month-T-Bill-ETF-2017-Form-8937.pdf) supports one new share per two old on November 30, 2017. Issuer records leave 14,747 of 14,748 fund-sessions unsupported. SPY and IEF each lack 4,916 sessions. BIL lacks 2,646 before and 2,269 after its split. No split terms conflict in the observed overlap.

The [prior split review](SPLIT_HISTORY.md) also counted two short EODHD receipts when evaluating Marilux. They cannot independently check EODHD. The historical pilot includes a flagged SPY price response. Empty provider records and quiet prices never fill issuer gaps. Obtain [consecutive issuer records](EVIDENCE.md#build-a-reviewed-ledger-from-consecutive-documents) declaring their coverage, including quiet periods. Check for additional sessions through the actual capture cutoff separately in [pilot refresh](P10_REFRESH.md).

## Reproduce

Use a private output directory and a new filename. The command does not contact any provider.

```sh
umask 077
uv run --locked --offline python -m quantlab.pilot_actions \
  --snapshot "$EODHD_SHA256" --issuer "$ISSUERS" \
  --start 2007-05-30 --through 2026-12-11 > "$OUT/actions.json"
```

Optional `--marilux-stdin < "$NOTES"` reads a private JSON transcription of disputed rows, up to 64 KiB. Use the original cash paid per share in the units at the ex-date. Split-adjusted values can differ. The following input is invented.

```json
{"BIL":{"2024-01-03":{"paid":"2024-01-05","cash":"0.123456"}}}
```

A supplied row must refer to an active issue. The report retains the transcription digest, quoted values and source URL. The digest identifies the transcription only. `payment_corroborated` counts conflicts for which a secondary date supports one source and original cash exactly matches the issuer. Omitting notes yields zero corroborations. Both cases preserve the full conflict count.

Review `issuer_unverified` for unsupported ranges and `conflicts` for competing terms, including an explicit no-split claim opposing a provider event. Read these independently. A conflicting provider assertion can concern a date with issuer coverage. Exit 2 means review remains open. Exit 0 only clears these checks. Neither authorizes research, resolves cash differences or approves a dataset.
