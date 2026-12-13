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

The issuer input is a **reviewed transcription**. For supported iShares `.xls`, State Street SPY/BIL `.xlsx` and Invesco QQQ `.xlsx` files, the verifier also parses the source worksheets and checks reviewed cash against the original. Retain the original formats and filenames. The verifier cannot authenticate downloads, read arbitrary PDFs or establish the completeness of a transcription. Compare the rows with the originals before relying on them.

An issuer document previously attached at import remains independent of the price provider. Reusing it supplies only one issuer witness. Hash comparisons reject reuse of price-provider files, import receipts and known distribution workbooks offered as split records. The BIL split notice attached at import supports only the November 30, 2017 reverse split. A renamed file retains the same limits.

## Several issuer reports for one dividend history

QQQ and VNQ can use `"dividends": {"periods": [...]}` in schema 1. Supply one to 40 ordinary dividend objects like the one above. Each needs its own distinct source document, receipt, coverage interval and at least one payment. List adjacent calendar intervals in order, including intervening weekends. If the documents leave a gap, use separate records and compare the periods separately. The outer bounds come from the first and last verified periods. Each raw file hash appears in `document_sha256` in source order and the ledger hash covers the canonical JSON periods array, including the transcriptions.

- **QQQ** — Check the [Invesco US annual 1099 files](https://www.invesco.com/us/en/accounts/tax-center/etf-tax-center.html) in the Primary ICI Report worksheet. Match the fund, ticker and CUSIP. Use ex-dividend date and total distribution per share. Keep special payments and corrections. A payment in January can belong to a December ex-date.
- **VNQ** — A [Vanguard Form 8937](https://investor.vanguard.com/investor-resources-education/taxes/form-8937) may give only record dates and actual total distributions. Verify the ETF share class. Return of capital is already included in the total. When cross-checking with a separate [issuer calendar](https://investor.vanguard.com/content/dam/retail/publicsite/en/documents/taxes/DIVDAT_012025.pdf), add a `schedule` object to that period with `file`, `received`, `url`, `sha256` and `ex_dates`. List every scheduled ex-date in row order as a YYYY-MM-DD string. Record and payable dates cannot stand in for ex-dates. Schedule-assisted comparisons always require review until actual ex-dates are confirmed with an original issuer report.
- **GLD** — The [sponsor FAQ](https://www.spdrgoldshares.com/media/GLD/file/GLD-FAQs-January-2025.pdf) describes the treatment of proceeds from gold sales for expenses. That statement alone cannot support an empty ledger covering every type of cash payment over a historical interval.

Every source in a multi-document ledger is checked for reuse of price-provider files, including staged files and individual CSVs extracted from provider ZIPs. Keep the original file extension when a link points to a supported workbook. Do not use any of those cash reports to establish split coverage. Keep original sources and supporting schedules with each private record. The verifier checks the agreement of transcribed dates and the integrity of the original documents. Review PDF contents manually.

## Source workbook checks

- For [Vanguard Real Estate ETF](https://advisors.vanguard.com/investments/products/vnq/vanguard-real-estate-etf), use the Distribution table’s CSV export. Keep `Distribution_Real_Estate_ETF.csv` unchanged. The reader groups the original six-decimal components by ex-dividend date and rejects duplicates, unknown components and conflicting record or payment dates. It sums each income, return of capital, long-term gain and 1250 component once in this export format. Compare those sums with reviewed totals. Never add those components to a separate annual total. Limit coverage to the observed ex-dates. The date picker can refer to the payment dates instead.

- For iShares US SpreadsheetML `.xls` files, the fund name in Holdings must agree with the ETF. The Historical sheet must include every regular session in the declared range. Its Ex-Dividends column must agree exactly with Total Distribution on the Distributions sheet. The verifier ignores NAV for price purposes. It restores historical per-share amounts from this split-adjusted format by multiplying by reviewed later split ratios. Supply all such splits through the workbook vintage, including events after the last payment. Confirm the issuer’s share basis before using another format.
- For SPY and BIL, the State Street `.xlsx` reader sums cash and both capital-gain columns and checks the ticker and dates. Zero-dollar observations contribute to schedule review but never count as a payout.
- For QQQ the annual Invesco `.xlsx` reader checks the Primary ICI Report for the declared year, the trust name, CUSIP and ticker. It uses the ex-date and total distribution per share. Estimated rows, duplicate dates and formulas in the checked QQQ fields stop the import. A five-decimal payment may appear exactly or as its 17-significant-digit binary64 serialization in the worksheet. The reader accepts only those representations. An adjacent floating-point value fails even when it would round to the same payment. This check applies only to reading the original workbook. Provider cash comparisons remain exact.
- For all three formats the reviewed and parsed positive payments must match exactly across the stated interval. A mismatch stops the command before qualification. Other issuer documents still depend on manual review. Independent means a source separate from the price feed. Two sheets from the same publisher are an internal consistency check.

## Reading the report

The `independent_events` section records the SHA-256 of the supplied evidence record, the hash and date range of each ledger, and per-fund outcomes. All ten ETFs need both ledgers over every return interval. The opening close is the starting valuation. Its own ex-date falls outside the first return.

1. Compare native and independent actions on their covered dates. Flag missing, extra or unequal amounts and ratios at exact decimal precision, including differences below the price tolerance. A Marilux pair without native actions can still be checked using complete independent ledgers.
2. Reconstruct every consecutive return and backward factor using those independent events and the [same price checks](HISTORY.md#reading-the-checks). The 1 bp thresholds apply separately. A convention diagnostic can explain a discrepancy but leaves it flagged. Cash is never added a second time to an adjusted return.
3. Treat `UNVERIFIED` as missing evidence and `REVIEW` as a discrepancy requiring investigation. An independent split ledger may support volume diagnostics while cash remains unresolved. The `splits_verified` field indicates complete split evidence without a secondary review flag or known native split disagreement. The separate price and volume checks still apply.

## Additional safeguards

- **Partial evidence.** When cash and split ledgers both cover some return dates, check that overlap starting with the preceding close. Inspect `overlap_first`, `overlap_through` and `overlap_returns_checked`. A discrepancy can trigger review even with only one covered return. Clean partial checks leave the requested window unverified and the full-window `returns_checked` at zero. An incomplete primary EODHD action feed also prevents a pass.
- **Cash spacing.** Flag intervals exceeding 55 calendar days for IEF and TLT, 120 for SPY, QQQ, IWM and VNQ, or 400 for EFA and EEM. The screen includes both edges of the covered ex-date interval. These conservative investigation thresholds can catch an empty ledger even if raw and adjusted prices agree. They cannot establish that every payment was recorded. GLD and BIL have no positive-cash frequency test. The [separate BIL workbook cadence check](HISTORY.md#input-contracts) counts zero-dollar observations.
- **Split coverage.** Check covered dates against [EEM’s three-for-one split on July 24, 2008](https://www.nasdaqtrader.com/content/phlxmemos/2008/Jul/1410-08.pdf) and [BIL’s one-for-two reverse split on November 30, 2017](https://www.ssga.com/library-content/products/fund-docs/etfs/us/tax-documents/SPDR-Bloomberg-Barclays-1-3-Month-T-Bill-ETF-2017-Form-8937.pdf). Missing or contradictory terms require review. These notices cannot fill an absent ledger.
- **Earlier scoped windows.** For June 9, 2005, check the three-for-one splits of [EEM and EFA](https://www.sec.gov/Archives/edgar/data/83246/000114420410047411/v195623_424b2.htm) and the two-for-one split of [IWM](https://www.sec.gov/Archives/edgar/data/19617/000089109210003915/e40091fwp.htm).
- **Gradual factor changes.** Between cash or split events, the adjusted-to-raw close ratio should remain stable. A change over 1 bp against an earlier value can trigger `cumulative_factor_drift` even if each daily change falls below the threshold. The comparison restarts at an event, a missing close or a threshold breach.

A passing action report covers these data checks only. Research authorization remains a separate decision.
