# P14.2 · Five disputed ex-date closes

**December 13, 2026 · Review open.** Both IEF observations favor EODHD. Published cent prices fit both SPY feeds on all three dates. Preserve both originals and the [study block](P13_STUDY.md). The review found no authenticated exchange close or proof that the public series have independent suppliers.

## Which dates merit further work?

The first IEF discrepancy occurs on **September 4, 2007**, the next exchange session after the [fund’s August 31 primary listing transfer from Amex to NYSE Arca](https://www.sec.gov/Archives/edgar/data/1100663/000119312507193196/d497.txt). The [contemporaneous NYSE announcement](https://mondovisione.com/media-and-resources/news/five-ishares-fixed-income-funds-transfer-to-nyse-arca-nyse-group-now-lists-130-i-2011124/) explicitly identifies IEF. The two vendors agree throughout the study up to and including the transfer date. Of the 45 IEF differences, 44 occurred by the end of 2008. This timing suggests checking the listing and closing-price fields around the transfer. It cannot establish a cause.

Of the [268 disputed closes](CLOSE_UNCERTAINTY.md), five coincide with an issuer ex-date. Neither endpoint differs. The table uses unadjusted USD per share. Published prices come from the **Close Price** column in Digrin’s [IEF](https://www.digrin.com/stocks/detail/IEF/) and [SPY](https://www.digrin.com/stocks/detail/SPY/) tables, read December 13. Treat these as secondary transcriptions.

| ETF | Ex-date | EODHD | Marilux | Published | Close difference, bp | Unit difference, bp |
|---|---|---:|---:|---:|---:|---:|
| IEF | 2007-09-04 | 83.65 | 84.00 | 83.65 | +41.841004 | +0.165512 |
| IEF | 2007-11-01 | 84.86 | 85.00 | 84.86 | +16.497761 | +0.057355 |
| SPY | 2010-06-18 | 111.73 | 111.729 | 111.73 | −0.089501 | −0.000424 |
| SPY | 2011-09-16 | 121.52 | 121.521 | 121.52 | +0.082291 | +0.000421 |
| SPY | 2015-12-18 | 200.02 | 200.0208 | 200.02 | +0.039996 | +0.000241 |

For raw closes E and M, the close column measures `10,000 × (M/E − 1)`. At a fixed issuer distribution D, a higher reinvestment price buys fewer shares. The last column measures `10,000 × ((1 + D/E)/(1 + D/M) − 1)` assuming the same split terms and ex-date cash on both paths. Each row isolates one reinvestment. Neither column measures a portfolio return. The [September IEF adjustment discrepancy](P12_PRICES.md) is a separate issue.

- The [pinned Yahoo archive](https://www.kaggle.com/datasets/jacksoncrow/stock-market-dataset) gives IEF closes of 83.6500015258789 and 84.86000061035156. Its split-adjusted prices are comparable under the EODHD no-split assumption. Both observations fit EODHD within half a cent and exclude the Marilux value.
- [UBS’s SEC filing](https://www.sec.gov/Archives/edgar/data/1114446/000111444615005852/tc2960467i_0fwp.htm) identifies SPY on NYSE Arca and reports a Bloomberg-based $200.02 close on December 18, 2015. UBS describes the data as unverified. The two vendor values differ by $0.0008. The inclusive half-cent test retains both, even though one matches the printed decimal exactly.

Seek IEF’s August 31, September 4 and November 1, 2007 listing-market and consolidated records first. Check exchange identity, auction and last-sale definitions, timestamps, sale conditions and any corrections. [NYSE closing prices](https://www.nyse.com/data-products/catalog/taq-nyse-closing-prices) and [Arca trades](https://www.nyse.com/market-data/historical/taq-trades) list historical ranges spanning these sessions. Confirm field precision, licensing and actual symbol coverage before obtaining data. Another cent-level SPY table cannot resolve the sub-cent choice.

## Which quotes also set rebalance prices?

For every schedule, compare consecutive XNYS sessions and flag the first close of each new period. The opening close establishes initial positions. The report lists each affected date under `reset_disputes`, in descending order of absolute price difference relative to EODHD. Different schedules can share dates.

| Reset schedule | Disputed SPY closes | Disputed IEF closes | Disputed BIL closes |
|---|---:|---:|---:|
| Annual | 2 | 0 | 0 |
| Quarterly | 5 | 0 | 0 |
| Monthly | 8 | 2 | 0 |

The two IEF dates above are the only disputed monthly resets that also carry a distribution. The largest disputed SPY reset is January 3, 2012 at −0.392157 bp. See the [conditional calculation](P14_UNCERTAINTY.md) for how much uncertainty remains after isolating the two IEF dates.

## Source checks

The signed comparison here and the [dividend review](DIVIDEND_CLOSES.md) use the same secondary transcriptions. Agreement between the reports does not add an independent observation. The dividend review rounds its unsigned reinvestment bound upward. The signed comparison retains the direction of the difference.

The ex-date, paired adjustment, dividend and rebalancing checks compare issuer file hashes against their staged inputs. A renamed provider file or an extracted CSV from a price ZIP cannot serve as independent issuer evidence. Different hashes alone cannot establish independent data suppliers.

## Offline replay

The [diagnostic](src/quantlab/exdate_prices.py) checks the pinned public CSV, replays the EODHD pilot and paired ZIP inventory, and compares the verified issuer ex-date set with the pilot. The comparison also requires the exact study-period split coverage and the expected pilot split terms for all three funds. A missing BIL reverse split or an unexpected SPY or IEF split stops the comparison. All supplied distribution amounts must be positive, including on days when the two closes agree. It uses exact fractions before decimal display. It does not retrieve websites or authenticate the two manual transcriptions. Review those against the linked tables. Keep the result outside Git.

```sh
export QL_HOME="$HOME/.quantlab"
uv run --locked --offline python -B -m quantlab.exdate_prices \
  --eodhd-snapshot "$EODHD_SHA256" --inventory "$NEW_PRICE_INVENTORY" \
  --issuer "$ISSUERS" --public "$P12/IEF.csv"
```

Use the same pilot, paired inventory and issuer folder as the [paired review](CLOSE_UNCERTAINTY.md#offline-replay), plus the original [IEF CSV](P12_PRICES.md). A complete review exits 2 with `status=REVIEW`, `research_authorized=false` and 4,917 sessions. The original output SHA-256 was `b3f05e9483d48154cb300ad97f83514c352ad10fc8b3ec51fed9e13a1d8db99e`. A different input or transcription can change the digest. No data correction or release follows from this report.
