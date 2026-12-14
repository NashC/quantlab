# P13.2 · Which cash amounts reproduce the archived adjustments?

**December 13, 2026 · Review open.** One calculation reproduces all 14,751 adjusted closes in the [EODHD pilot](EODHD_HISTORY.md) within half of the last quoted decimal place. This tests internal consistency. The comparison does not establish market prices, verify missing splits or resolve when cash became available.

## Replay the three cash assumptions

Use the verified three-fund pilot snapshot and issuer directory from the [P11 brief](P11_EVIDENCE.md). The [diagnostic](src/quantlab/treasury_actions.py) replays original inputs offline. It requires the same May 30, 2007 to December 11, 2026 endpoints for prices, dividends and splits, the complete session calendar and matching ex-date sets. Investigate missing events separately before comparing amounts. Write the result to a fresh private path.

```sh
umask 077
uv run --locked --offline python -B -m quantlab.treasury_actions \
  --home "$QL_HOME" --eodhd-snapshot "$EODHD_SHA256" --issuer "$ISSUERS" \
  > "$OUT/treasury-actions.json"
```

A completed review prints JSON and exits 2. Check the report's snapshot and issuer hashes, capture issues and fund flags. The command never grants research authorization or modifies a source.

Each column below counts adjusted prices outside the inclusive $0.00005 tolerance across 4,917 sessions per fund. The model treats raw closes as given and assumes nearest rounding to four decimal places.

| ETF | Issuer workbook cash | EODHD `unadjustedValue` | EODHD `value` restored to ex-date units |
|---|---:|---:|---:|
| SPY | 110 | 0 | 0 |
| IEF | 1,521 | 0 | 0 |
| BIL | 174 | 1,143 | 0 |

For each distribution, multiply `value` by all **subsequent** new-shares-per-old ratios. BIL’s November 30, 2017 reverse split therefore halves earlier amounts. The restored field differs from `unadjustedValue` on 16 BIL ex-dates, all before that split. On SPY and IEF the two fields agree. A small difference on one ex-date can affect many earlier prices. The counts measure affected observations under each model, never the number of erroneous dividends.

Start with one unit of adjustment at the final close. Working backward, multiply by `1 / split_ratio − cash / preceding_raw_close` at each boundary. Cash is dollars per post-event share. Compare raw price times accumulated factor to every quoted adjusted price without intermediate rounding. The checker uses exact fractions and reports the largest absolute residual. This is a reconstruction of a discount convention, distinct from reinvesting cash at the ex-date close.

## Cross-check without supplying the cash amounts

For each interval between declared events, intersect the possible adjustment factors from every quote. Each quote permits factors between `(adjusted − 0.00005) / raw` and `(adjusted + 0.00005) / raw`. Given the adjacent factors and assumed split ratio, implied cash is `preceding_raw_close × (1 / split_ratio − before_factor / after_factor)`. The checker evaluates the extreme combinations. It withholds a bound if either interval has no common factor. Display rounding never determines compatibility.

All 446 intervals have a common factor. None of the 443 boundaries permits an unchanged factor across both intervals. Local bounds test one event at a time. The full reconstruction additionally tests the joint path and terminal anchor.

- **SPY** · All five flagged dates admit the issuer amount and exclude zero cash under the no-split assumption. The original return flags remain visible. A model built from this publisher’s quotes cannot fill the [4,666 unsupported split sessions](P11_ISSUER.md).
- **IEF** · September 4, 2007 implies approximately $0.33359752 to $0.33360818, consistent with both $0.333602 and $0.33360. The [Marilux pair check](P12_PRICES.md#paired-follow-up) found an adjusted move within 0.0063 bp of price only. The two providers disagree on the raw close as well.
- **BIL** · Both disputed 2008 ex-dates admit the issuer cash. On November 3 the interval of approximately $0.04716554 to $0.04717804 admits the restored $0.047175 and excludes the reported $0.04718. The reverse split boundary admits zero cash with one new share per two old. Neither calculation determines a payable date. March’s issuer date precedes entitlement, and November 11 versus 12 still needs [event-specific evidence](P12_ISSUER.md).

Preserve the original fields in the warehouse. Continue using reviewed issuer terms in independent economic reconstructions. A close fit to one publisher's rounded quotes cannot authorize a correction or an investment study.

## Read the split evidence separately

Each fund reports `issuer_split_sessions` and `issuer_split_gaps` for the 4,916 return intervals. Only issuer records in the supplied directory count. Provisional records cannot close gaps. This directory confirms the BIL split on November 30, 2017 and supplies no other split coverage. The [broader review](P11_ISSUER.md) also checks separate EODHD receipts against the proposed Marilux data. It leaves 4,666 SPY sessions unsupported. EODHD cannot independently confirm its own adjustment model.
