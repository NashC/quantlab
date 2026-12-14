# Five disputed closes on distribution dates

**December 13, 2026.** Three SPY differences disappear at cent precision. Both IEF dates have secondary evidence for the EODHD close. For an exploratory sensitivity check, use the two EODHD prices with issuer cash and retain the staged Marilux prices as alternatives. Neither IEF close is authenticated by a venue record. No prices were replaced, no cash was added to a source file and no research release was granted.

Across the 4,917 sessions per ETF in the [three-fund review](CLOSE_UNCERTAINTY.md), the feeds agree on entry and exit. Five of 268 different closing prices coincide with issuer distributions. BIL has none. The last column measures the isolated effect of each price choice on future units after ex-date reinvestment, with identical cash per share.

| Fund | Ex-date | EODHD USD | Marilux USD | Issuer cash USD | Public comparison | Unit spread, bp |
|---|---|---:|---:|---:|---|---:|
| IEF | 2007-09-04 | 83.65 | 84.00 | 0.333602 | EODHD only | 0.165513 |
| IEF | 2007-11-01 | 84.86 | 85.00 | 0.296534 | EODHD only | 0.057355 |
| SPY | 2010-06-18 | 111.73 | 111.729 | 0.531280 | Both at $111.73 | 0.000424 |
| SPY | 2011-09-16 | 121.52 | 121.521 | 0.624954 | Both at $121.52 | 0.000422 |
| SPY | 2015-12-18 | 200.02 | 200.0208 | 1.211550 | Both at $200.02 | 0.000241 |

For positive cash D and low and high quotes L and H, the calculation is `10,000 × ((1 + D/L) / (1 + D/H) − 1)`. Each row rounds upward to a millionth of a basis point. Combine exact ratios multiplicatively before rounding. The bound concerns fractional shares bought with the distribution. Trading, drawdown, payment-date cash availability and omitted distributions require separate checks.

## Evidence and remaining questions

- **SPY.** The [Digrin dividend table](https://www.digrin.com/stocks/detail/SPY/) reports the three cent values above under Close Price. An indexed [December 2015 UBS filing](https://www.sec.gov/Archives/edgar/data/1114446/000111444615005852/tc2960467i_0fwp.htm) also reports $200.02. The full filing was unavailable on direct retrieval. These are transcriptions without local document hashes. A cent quote cannot distinguish the fine precision of the two feeds. Preserve every digit and retain the separate [SPY split gap](P11_ISSUER.md).
- **IEF.** The [Digrin IEF table](https://www.digrin.com/stocks/detail/IEF/) and [pinned Yahoo archive](P12_PRICES.md) agree with EODHD within half a cent on both dates. Upstream overlap is possible. Yahoo's split-adjusted prices assume no IEF split over the overlap. The [August 31 transfer announcement](https://mondovisione.com/media-and-resources/news/five-ishares-fixed-income-funds-transfer-to-nyse-arca-nyse-group-now-lists-130-i-2011124/) and [2007 iShares prospectus](https://www.sec.gov/Archives/edgar/data/1100663/000119312507211100/d497.txt) identify NYSE Arca as IEF's listing venue. September 4 was the next study session after the transfer. That timing provides a lead, without establishing why the quotes differ.
- **Cash.** The [P13 adjustment replay](P13_ACTIONS.md) admits issuer cash and excludes zero at all five dates under EODHD's assumed split terms and quote precision. On September 4 the earlier staged Marilux dividend CSV lacks the issuer row. Its paired adjusted return is just 0.006221 bp above price only and 39.733814 bp below the issuer-based backward prediction. With issuer cash the two raw paths imply −18.587830 bp versus +23.009508 bp. Correcting only the missing cash can reverse the return direction. On November 1 the staged cash matches and both adjusted moves fit backward discounting within 0.006 bp. The two reconstructed returns still differ by 16.573932 bp.

Prioritize NYSE Arca's September 4, then November 1 closing auction or official close record, the consolidated last eligible sale, conditions and any later corrections. Keep the issuer's NAV separate. Use the [supplemental quote format](P9_PRICE_EVIDENCE.md) to replay new observations. Even a claimed venue record requires document review.

## Separate prices, cash and quote definitions

All five prior closes agree exactly between the two deliveries. The staged Marilux distribution file matches issuer amounts at three of these dates, lacks the first IEF payment and records $0.624950 for SPY on September 16, 2011 against $0.624954 from the issuer. On the Marilux prior close that last difference contributes −0.000329 bp to the daily return. Missing cash has no reported amount difference. Its separate omission scenario appears in the [cash review](STUDY_ACCEPTANCE.md#separate-amount-discrepancies-from-absent-cash).

Schema 2 reports common matches separately for each quote basis in `matches_by_basis`. An auction and a consolidated last sale can legitimately differ. The combined field remains conservative. Repeated sources or document hashes for one symbol, date and basis are rejected. The transcription digest identifies the exact manually recorded observations used in the comparison. It cannot authenticate the underlying publication or prove independence.

## Offline replay

Use the [P13 pilot and issuer inputs](P13_ACTIONS.md), the original Marilux dividend inventory, the later paired ZIP inventory and the [pinned IEF.csv](P12_PRICES.md). Choose a fresh private output file outside Git.

```sh
umask 077
uv run --locked --offline python -B -m quantlab.dividend_closes \
  --home "$QL_HOME" --reference "$EODHD_SHA256" --events "$ISSUERS" \
  --inventory "$MARILUX_INVENTORY_SHA256" --paired-inventory "$NEW_PRICE_INVENTORY" \
  --public-ief "$INPUT/IEF.csv" > "$OUT/dividend-closes.json"
```

Expect a JSON report with `status=REVIEW` and exit 2. The [checker](src/quantlab/dividend_closes.py) discovers disputed ex-dates from the deliveries and records the P13 report hash. It reuses the reviewed public transcriptions without network access. Optional `--additional "$INPUT/quotes.csv"` accepts only these disputed dates and symbols. Each raw quote needs to match every observation within $0.005 to appear in `common_matches`. Null means no evidence, an empty list means no common match. Cent agreement additionally requires both feed prices to sit strictly within half a cent of the same displayed cent. No evidence count or disposition changes [study readiness](P13_STUDY.md).
