# P14.3 · Which payments did the adjusted prices reflect?

**December 13, 2026 · Review open.** The staged Marilux dividend CSVs reproduce all 14,751 paired adjusted closes to the nearest $0.0001, including the effect of leaving out the September 2007 IEF distribution. The two Marilux exports agree internally. The [issuer records](P13_ACTIONS.md) still matter for deciding which distributions investors earned. Preserve both versions.

## Rank cash discrepancies by economic impact

**December 14 replay.** Investigate IEF on September 4, 2007 first. Including the missing $0.333602 raises the reconstructed **one-day IEF return by 39.648443 bp** using either provider's prior close of $84.14. On Marilux it changes the sign from negative to positive. On EODHD the return remains negative. The [disputed raw closes](P14_PRICES.md) still require separate evidence.

All 19 differences between recorded amounts fit rounding to the coarser printed precision, including ties. Twelve dates admit both amounts under the Marilux adjustment model. Seven admit only the staged amount. This precision check alone cannot identify the vendor's rounding policy. The largest one-day impact among these 19 is **0.004259 bp** on July 2, 2018 for BIL.

| Fund | Paired amount differences | Missing rows | Largest ending wealth spread from amount choices, bp |
|---|---:|---:|---:|
| SPY | 7 | 0 | 0.001166 |
| IEF | 8 | 1 | 0.002020 |
| BIL | 4 | 0 | 0.008629 |

The last column holds the raw price path fixed and allows either amount on every disputed date with two observations. It reports the larger of the two feeds' high-to-low relative spreads, rounded up to six decimal places. The omitted payment is excluded from this column. These sensitivities cover single-fund ex-date reinvestment under the assumed splits. They cannot establish what a portfolio earned or qualify the vendor's adjusted prices.

Run the [reconciliation](src/quantlab/cash_reconciliation.py) with the [original three-fund EODHD pilot](P13_ACTIONS.md) and the same inputs as the paired check below. Keep the JSON in a fresh private directory.

```sh
umask 077
uv run --locked --offline python -B -m quantlab.cash_reconciliation \
  --home "$QL_HOME" --reference "$EODHD_SHA256" --paired-inventory "$NEW_PRICE_INVENTORY" \
  --dividend-inventory "$MARILUX_INVENTORY_SHA256" --issuer "$ISSUERS" \
  > "$OUT/cash-reconciliation.json"
```

Expect exit 2 and a complete `REVIEW` report. An error or absent report stops the review. The input window is the fixed [Treasury protocol](PORTFOLIO_STUDY.md). The two inventories remain separate. No data is downloaded or written to the archive.

- `findings` ranks events by the largest absolute one-day return change across the feeds. Each feed uses its own raw closes for both scenarios. The signed change is the issuer amount less the staged amount, multiplied by new shares per old share and divided by the prior close. A missing observation stays null. Only its omission scenario models no payment. Each row also shows the effect of backward discounting versus economic reinvestment with issuer cash.
- `affected_portfolios` names the proposed allocations holding the fund. Under `funds`, `terminal_relative_bp` includes omissions and amount changes. `amounts_only_relative_bp` isolates the net effect of amount changes. `amounts_only_spread_bp` allows those changes to compound adversely. The full relative effect must match an independent fractional-share reconstruction.
- `proposal_sha256` binds the original inventories, issuer evidence, pilot, [correction heads](ACTION_CORRECTIONS.md), protocol and proposed changes. Each fund preserves both ledger hashes and before/after terms. This scenario replaces **all** disputed terms with issuer terms for comparison. The [IEF-only scenario](IEF_RECONSTRUCTION.md) isolates the missing row. Neither changes the vendor's delivery.
- Schema 2 checks the entire staged adjustment path even when every cash amount matches. Each fund records the first and last failed close, the number of exceptions and any gaps in expected issuer cash coverage. Such findings hold the affected study for review. The separate `reference_issuer_excluded` and `reference_unbounded` dates describe the EODHD adjustment model. They do not establish an issuer error.
- Replay after an input or decision changes. Review the listed pilot decisions, split gaps and payment issues separately. For a suspected omission, require fresh evidence of the actual vendor adjustment before revisiting release. No classification grants approval.

## Replay the two deliveries separately

Use the original three-fund ZIP inventory through December 11 and the earlier dividend inventory described in the [evidence brief](P11_EVIDENCE.md). This read-only comparison checks both archived deliveries, the XNYS calendar and issuer workbooks. It does not require new downloads, an approved snapshot or a live account. Use the locked environment and a fresh private output directory.

```sh
umask 077
uv run --locked --offline python -B -m quantlab.paired_actions \
  --home "$QL_HOME" --paired-inventory "$NEW_PRICE_INVENTORY" \
  --dividend-inventory "$MARILUX_INVENTORY_SHA256" --issuer "$ISSUERS" \
  > "$OUT/paired-actions.json"
```

Expect exit 2 with a complete JSON report marked `REVIEW` and `research_authorized=false`. Check the inventory IDs and issuer digest. The [diagnostic](src/quantlab/paired_actions.py) applies the [same backward discounts and rounding intervals as P13](P13_ACTIONS.md) to each fund’s **own Marilux raw closes**. It assumes the [documented BIL reverse split](https://www.ssga.com/library-content/products/fund-docs/etfs/us/tax-documents/SPDR-Bloomberg-Barclays-1-3-Month-T-Bill-ETF-2017-Form-8937.pdf) and no other splits. The opening close on May 30, 2007 sets the starting point. Every comparison uses 4,917 closes through December 11, 2026.

| Fund | Issuer / staged ex-dates | Closes outside $0.00005 using issuer cash | Outside using staged cash | Dates where the adjacent blocks exclude issuer cash |
|---|---:|---:|---:|---|
| SPY | 78 / 78 | 113 | 0 | 2011-09-16, 2016-06-17, 2017-12-15 |
| IEF | 235 / 234 | 74 | 0 | 2007-09-04, 2008-02-01 |
| BIL | 129 / 129 | 529 | 0 | 2017-07-03, 2018-07-02, 2018-12-03 |

The last column uses every quoted close between successive events to constrain a common adjustment factor. All 446 blocks admit such a factor. A difference at one boundary can affect many earlier closes. Seven of the eight dates have a staged cash entry differing from the issuer by at most $0.000039. The eighth is missing entirely.

### Amount differences and missing observations

The schema 2 report preserves the recorded cash separately from the modeled zero in the absence scenario. Of 442 issuer distributions, **19** have a different recorded amount and **one** is absent from the staged CSV. For 12 of the 19 differences both values fit the implied cash interval. The other seven favor the staged amount under this model. The dashboard lists four BIL dates, nine IEF dates and seven SPY dates. It counts a missing row with a conflicting adjustment once.

To flag an omitted adjustment, the issuer event must lack a staged cash row, have no simultaneous split and admit an unchanged factor while excluding issuer cash. The surrounding blocks must be consistent and the entire staged path must fit to within half a quoted step. Only IEF on September 4, 2007 passes all those checks.

## IEF · September 4, 2007

Only this date among 443 event boundaries admits an unchanged factor. Assuming no split, the two surrounding blocks imply approximately **−$0.00003173 to +$0.00002217** per share under the discount model. The negative endpoint reflects rounding uncertainty. Zero fits, while the [iShares workbook](https://www.ishares.com/us/products/239456/) amount of $0.333602 lies far outside the interval. The separate [EODHD reconstruction](P13_ACTIONS.md) admits that amount.

This supports an omitted adjustment in the staged prices. The `staged_omitting_absent` scenario applies no discount for the missing CSV row. The report lists it in `staged_missing`, preserving the distinction between missing data and a confirmed zero payment. Keep the [$83.65 versus $84.00 close dispute](P12_PRICES.md) separate. Correcting cash alone can reverse the sign of the reconstructed return.

## SPY · How large a split could the quotes hide?

For prior and current raw closes P and Q, adjusted prices A and B, and issuer cash D per post-event share, the implied new shares per old share equal `P / (A × Q / B + D)`. Raise A by $0.00005 and lower B by the same amount for the minimum ratio. Reverse the shifts for the maximum. The daily test holds issuer cash fixed and permits independent rounding on each adjacent quote. It is weaker than jointly fitting all closes in a block.

All 4,916 daily SPY intervals include one, and the full set lies within **0.99999650 to 1.00000322**. A two-for-one or one-for-two change embedded in these adjustments would fail the test. The price feed could omit a real event from both series. Its own ratios cannot certify the [4,666 unsupported sessions](P11_ISSUER.md). The [trust prospectus](https://www.sec.gov/Archives/edgar/data/884394/000095012310007715/y02819e497.htm) discusses index constituent splits when constructing portfolio deposits. Obtain explicit coverage of the trust units themselves under [US SPY](https://www.ssga.com/us/en/intermediary/etfs/state-street-spdr-sp-500-etf-trust-spy), CUSIP 78462F103.

## BIL · Cash earned versus cash available

The two staged amounts agree exactly with the [issuer workbook](https://www.ssga.com/library-content/products/fund-data/etfs/us/spdr-etf-historical-distributions.xlsx) on March 3 and November 3, 2008, at $0.086739 and $0.047174 per original share. Both amounts fit the adjustment intervals. Neither interval identifies a payable date.

[Quotelinks](https://www.quotelinks.com/dividends/bil.html) also lists March 5 and November 5 as record dates and March 11 and November 12 as payment dates. Upstream independence is unknown. Its November amount of $0.0944 differs from rounding twice the original amount ($0.094348) directly to four places. Treat it as a date lead only. [NSCC’s holiday notice, page 3](https://www.dtcc.com/-/media/Files/pdf/2008/10/20/a6726.pdf#page=3) supports the shift from November 11 to November 12 in clearing. No BIL-specific original notice or broker credit was established. Continue to withhold payment-date simulation pending the [two historical records under CUSIP 78464A680](P12_ISSUER.md).
