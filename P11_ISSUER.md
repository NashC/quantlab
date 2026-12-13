# P11.2 · Split coverage and two BIL payments

**December 13, 2026 · Review remains open.** For the proposed Marilux study, 10,082 of 14,748 fund-sessions have uncontested split terms from at least one unflagged record. Earlier SPY dates still need evidence. BIL's November conflict has a settlement explanation. Its March dates appear to repeat February's. Preserve both sources and continue withholding the BIL payment-date path.

## Count coverage against the intended price feed

The study starts at the May 30, 2007 close. The following counts begin the next session and end December 11, 2026. The screen supplements the [earlier weekly comparison](SPLIT_HISTORY.md) with the archived historical EODHD receipts.

| Fund | Sessions with no split reported | Supported events | Unverified sessions |
| --- | ---: | --- | ---: |
| BIL | 4,915 | One new share per two old on November 30, 2017 | 0 |
| IEF | 4,916 | None reported | 0 |
| SPY | 250 | None confirmed | 4,666 |

[BIL's issuer notice](https://www.ssga.com/library-content/products/fund-docs/etfs/us/tax-documents/SPDR-Bloomberg-Barclays-1-3-Month-T-Bill-ETF-2017-Form-8937.pdf) agrees with the EODHD event. The pilot receipt covers 2,646 earlier and 2,269 later sessions for BIL. Both long IEF receipts cover the entire window. They share one publisher. Of the 10,082 supported sessions across all three funds, 10,081 rely solely on EODHD. Only the BIL split has both issuer and EODHD support. Both long SPY responses have fund-level warnings. Their empty split arrays cannot close May 31, 2007 through December 12, 2025. The weekly receipt covers December 15, 2025 onward within the study.

The [issuer-only screen](P10_ACTIONS.md) still leaves 14,747 sessions unsupported when checking **EODHD prices**. EODHD can inform checks of **Marilux prices** only if its upstream independence is satisfactory. It cannot verify itself. The counts above describe individual observations across separate records. No single eligible record covers all three funds. The screen also reports 366 cash differences.

### Replay privately

Use the original five evidence directories and a fresh output path, with the locked environment. `ISSUERS` is the reviewed issuer folder and `WEEK` the restored December 12 weekly receipt. Both are described in the [split review](SPLIT_HISTORY.md#check-the-originals-offline).

```sh
umask 077
base="$QL_HOME/providers/eodhd/historical"
uv run --locked --offline python -m quantlab action-evidence --provider Marilux \
  --start 2007-05-30 --through 2026-12-11 \
  --events "$base/pilot-20261211/delivery" \
  --events "$base/inception-spy-20261211/delivery" \
  --events "$base/inception-ief-20261211/delivery" \
  --events "$ISSUERS" --events "$WEEK" > "$OUT/independent.json"
```

Expect exit 2 and `REVIEW`. Count the sessions in `no_split_ranges`, the entries in `split_events` and the sessions in `unverified` separately. For a later price delivery add `--split-through` with its actual cutoff and account for every extra session. Do not extrapolate a quiet interval.

## When was BIL cash available?

**March 3 ex-date.** All nine monthly funds on that day in the [State Street workbook](https://www.ssga.com/library-content/products/fund-data/etfs/us/spdr-etf-historical-distributions.xlsx) repeat their February 5 record and February 11 payment dates. For each of the other eleven BIL ex-dates in 2008, the issuer lists the second and sixth subsequent XNYS sessions for record and payment. Applying this pattern to March yields March 5 and March 11. EODHD gives the same pair and [Marilux](https://marilux.dev/en/data/BIL/dividends) reports March 11. This is a candidate correction only. Seek the original declaration under the [then-current SPDR Lehman name](https://www.sec.gov/Archives/edgar/vprr/0707/07071189.pdf#page=2).

**November 3 ex-date.** Both records show November 5 as record date. State Street lists November 11 as payable. [NSCC notice A#6726, October 20, 2008, page 3](https://www.dtcc.com/-/media/Files/pdf/2008/10/20/a6726.pdf#page=3) explicitly shifts November 11 dividend payments to November 12 for the Veterans Day holiday. Exchanges remained open. This explains why a published November 11 date can coexist with November 12 settlement as suggested by the provider dates. The notice concerns clearing arrangements and cannot confirm BIL-specific receipt or broker availability. Its indexed text was accessible, but the legacy PDF URL returned HTTP 404 on direct retrieval. Obtain the original event record before accepting a change.

### Conditional impact on one distribution

Use issuer cash per original share `D`, EODHD unadjusted closes and fractional shares. Compare the share count after reinvestment on candidate day `c` with reinvestment on comparison day `b`. Assuming unchanged units, no intervening distribution, fees, interest or taxes, compute `10,000 × ((1 + D / close[c]) / (1 + D / close[b]) − 1)`. These are one-payment diagnostics. They do not score any portfolio.

| Candidate | Comparison | Change in basis points |
| --- | --- | ---: |
| March 11 | March 3 ex-date | −0.004116 |
| November 12 | November 3 ex-date | −0.024610 |
| November 12 | November 11 nominal date | −0.002232 |

The [decision brief](P11_EVIDENCE.md) recomputes these sensitivities where both vendors agree. It withholds a comparison when prices are missing, a date falls outside the observed sessions or a reported split or distribution intervenes. Reject the February comparison for March because the cash would precede the entitlement. A small estimated effect cannot authenticate either event.

## Further split evidence

For BIL and IEF, [SEC Form N-SAR, item 57 and instructions](https://www.sec.gov/about/forms/formn-sar.pdf#page=22) asks about share adjustments from stock splits or stock dividends. Match each response to the exact fund series and half-year. The year-end filing omits adjustments already reported for the first half. A positive answer needs event terms. SEC archive requests returned HTTP 403, so no new filing coverage is asserted. [Form N-CEN omitted that question](https://www.sec.gov/files/rules/final/2016/33-10231.pdf#page=298). [SPY filed as a unit investment trust](https://www.sec.gov/Archives/edgar/data/884394/000141036818000034/0001410368-18-000034-index.htm) and used a separate section without item 57. Prioritize an explicit dated SPY history from the sponsor, trustee or an independent action feed. Keep any new documents separate until provenance and [evidence eligibility](HISTORY_EVENTS.md) have been checked.
