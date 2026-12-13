# Split history for the SPY, IEF and BIL study

## Evidence reviewed on December 13, 2026

**All three full histories remain incomplete.** The opening close on May 30, 2007 is the baseline. Each fund needs evidence for 4,916 subsequent trading sessions through December 11, 2026. Two EODHD receipts and one issuer notice support 751 fund-session observations, including 750 with no split reported. The table counts distinct sessions within each fund.

| ETF | Dated split | Sessions with no split reported | Sessions still unsupported | Missing intervals, inclusive |
| --- | --- | ---: | ---: | --- |
| SPY | None documented | 250 | 4,666 | May 31, 2007 to Dec 12, 2025 |
| IEF | None documented | 250 | 4,666 | May 31, 2007 to Dec 12, 2025 |
| BIL | Nov 30, 2017, one new share for two old | 250 | 4,665 | May 31, 2007 to Nov 29, 2017 and Dec 1, 2017 to Dec 12, 2025 |

The [State Street BIL Form 8937](https://www.ssga.com/library-content/products/fund-docs/etfs/us/tax-documents/SPDR-Bloomberg-Barclays-1-3-Month-T-Bill-ETF-2017-Form-8937.pdf) establishes a ratio of 0.5 on the effective date. The [supplement to the Statement of Additional Information](https://www.sec.gov/Archives/edgar/data/1064642/000119312517353499/d481888d497.htm) corroborates the scheduled reverse split. Both documents come from the same issuer.

The restored December 12 [weekly Pi receipt](collector/README.md#weekly-collection) covers SPY and BIL only. Each split request used December 15, 2025 through December 12, 2026, inclusive. The last trading day was December 11. Both original responses were empty JSON arrays. We checked the receipt, file hashes, response counts, recorded request dates and the corresponding collector version. The same delivery includes all 250 sessions of prices per fund. These checks matter because [EODHD documents silent empty responses for invalid dates](https://eodhd.com/financial-apis/api-splits-dividends). Both requests fit the [one-year free allowance](https://eodhd.com/help/plans). Each result supports only the requested period. A separate EODHD download has the same upstream source.

On December 13 a one-time IEF request used the Pi's shared quota manager and three free calls. We retained the original 250 daily bars, 12 distributions and empty splits response for December 15, 2025 to December 11, 2026 in a separate receipt. This is supplemental evidence. The ten-ETF scheduled collection still requests only IEF prices. Do not count the two EODHD receipts as independent publishers.

All 28 EODHD ex-dates match the issuers. Three amounts agree exactly. Four SPY, ten BIL and eleven IEF amounts differ by at most $0.000005 per share. Rounding issuer cash to five places with ties to even reproduces the SPY and BIL amounts. For IEF, rounding half up reproduces all 12 amounts. The December 1, 2026 IEF payment distinguishes the two tie rules. These are possible explanations only. Keep those differences under review separately from the Marilux comparisons.

## Check the originals offline

Use the private receipt directory from a [verified restore](collector/backup/README.md) and the original [issuer evidence folder](HISTORY_EVENTS.md). Keep the reports private. Run from a QuantLab checkout with its locked environment.

```sh
umask 077
uv run --locked --offline python -m quantlab action-evidence \
  --events "$WEEK" --symbols SPY BIL --start 2025-12-12 --through 2026-12-11 \
  > "$OUT/week-only.json"
uv run --locked --offline python -m quantlab action-evidence \
  --events "$IEF_RECEIPT" --symbols IEF --start 2025-12-12 --through 2026-12-11 \
  > "$OUT/ief-only.json"
uv run --locked --offline python -m quantlab action-evidence \
  --events "$WEEK" --events "$IEF_RECEIPT" --events "$ISSUER_DIR" \
  --start 2007-05-30 --through 2026-12-11 \
  > "$OUT/split-support.json"
```

Set `IEF_RECEIPT` to the directory containing the supplemental receipt and its three original responses. The short comparisons each return `COVERED` for their own funds. The full comparison returns `REVIEW` with exit code 2 for conflicting cash amounts. All three `splits.status` values are `INCOMPLETE`.

Read `funds.<symbol>.splits` for each ETF.

- `split_events` lists supported dates, new shares per old share and the hashes of the records supporting each event.
- `no_split_ranges` lists consecutive trading sessions with explicit coverage and zero reported events. A change in supporting records starts a new range. Look up each `records` hash in `sources`. Two empty arrays have identical file hashes even when their symbols differ.
- `unverified` includes gaps, conflicting dates and days supported only by flagged records. The number of split events plus the session counts across both sets of ranges equals `expected_sessions`. The report never combines partial records into a qualifying ledger.

## Closing the gaps

Public summaries agree with the event pattern. Massive shows [BIL's reverse split](https://massive.com/quote/bil) and reports no recent splits for [SPY](https://massive.com/quote/spy) and [IEF](https://massive.com/quote/ief). Its recent-event display gives no explicit start date. Quotelinks shows no split on record for [SPY](https://www.quotelinks.com/chart/spy.html) or [IEF](https://www.quotelinks.com/chart/ief.html) and one for [BIL](https://www.quotelinks.com/chart/bil.html). It credits EODHD for market data. These summaries provide leads only.

Obtain [continuous issuer records](EVIDENCE.md#build-a-reviewed-ledger-from-consecutive-documents) or a single eligible independent receipt spanning the full requested panel. Check BIL's known event before accepting any long-range feed. The daily collector requests only prices for IEF. Waiting for more daily captures cannot establish earlier absences. If the price acquisition cutoff moves, extend `--split-through` to that session while keeping the study dates fixed. Rerun [qualification](HISTORY_QUALIFICATION.md) with the selected originals.
