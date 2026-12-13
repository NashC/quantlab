# P12.3 · IEF closing prices and the September 2007 distribution

**December 13, 2026 · REVIEW.** All 45 disputed IEF closes match a second published series on the EODHD side within half a cent. None match staged Marilux. The public history also shows an adjustment consistent with a September 4 distribution. Keep the raw inputs and [study block](P11_EVIDENCE.md) intact. We still need the paired Marilux adjustment, source lineage and listing-venue evidence.

## Where the evidence agrees and where it does not

[Oleh Onyshchak’s archived ETF prices](https://www.kaggle.com/datasets/jacksoncrow/stock-market-dataset) came from Yahoo Finance via yfinance according to the dataset description. The IEF member ends April 1, 2020. The archive defines `Close` as split-adjusted. Comparison to as-traded prices assumes EODHD’s covering IEF record correctly reports no splits during the overlap. The separate `Adj Close` series is used only for returns. Upstream providers may overlap.

- The public series covers 3,234 of 4,917 study closes. All 45 discrepancies greater than $0.005 are inside that overlap, including two outside [P11’s flagged return intervals](P11_PRICES.md). The result holds both at full supplied precision and after rounding the public price to cents.
- On the other 3,189 dates, the two study feeds agree. The public archive disagrees with both by more than half a cent on ten dates. Four fall to the half-cent boundary when rounding the public value to cents. Six remain on October 10 and November 13, 2007, March 13, 2009, January 2 and 4, 2013 and March 20, 2017. Seek the November 13 record first among these controls because the gap is about $0.11.
- [MarketParquet’s November 23, 2026 correction](https://marketparquet.com/changelog) explicitly revises the IEF October 21, 2008 close from $88.60 to $88.97. Those match the staged Marilux and EODHD observations respectively. This supports investigating a difference in closing conventions or a later correction. The publisher’s description alone cannot authenticate an exchange close or explain the other 44 cases.

## What the September 4, 2007 adjustment implies

The [iShares workbook](https://www.ishares.com/us/products/239456/) records $0.333602 per share, payable September 10. The [ETFIQ history sourced from Tiingo](https://etfiq.com/funds/ief/dividends/) shows the same amount and ex-date and leaves the payment date blank. The staged Marilux dividend file lacks the row. The following returns use each feed’s own August 31 baseline, with no split and a common cash scenario. The adjusted return uses the reported adjusted closes directly.

| Series | Price only, bp | With $0.333602, bp | Adjusted, bp | Adjusted minus with cash, bp |
|---|---:|---:|---:|---:|
| Yahoo archive | −58.2360 | −18.5876 | −18.6094 | −0.0218 |
| EODHD | −58.2363 | −18.5878 | −18.6726 | −0.0847 |
| Staged Marilux | −16.6389 | +23.0095 | Unavailable | Unavailable |

The $0.35 difference in raw closes nearly offsets the distribution. If the same raw prices recur, a Marilux adjusted move near −16.64 bp would be consistent with omitting cash. A move near +23.01 bp would be consistent with adding cash to the higher close. Compare within each feed first. Neither scenario validates the raw trade, payment timing or execution price.

## Offline replay

Keep the original [IEF.csv member](https://www.kaggle.com/api/v1/datasets/download/jacksoncrow/stock-market-dataset/etfs%2FIEF.csv) in private storage with its retrieval time. Its SHA-256 is `fb1935f038495d9c05224882b52cc66b419d7b1ff78f91e01651c84a6cb866e0`. The member contains no ticker column. The [checker](src/quantlab/ief_evidence.py) rejects every other digest and makes no network requests.

Use the same EODHD snapshot and staged inventory as the [P11 brief](P11_EVIDENCE.md). Choose a fresh private output directory for each run.

```sh
umask 077
uv run --locked --offline python -B -m quantlab.ief_evidence \
  --home "$QL_HOME" --eodhd-snapshot "$EODHD_SHA256" \
  --inventory "$MARILUX_INVENTORY_SHA256" --public "$INPUT/IEF.csv" \
  > "$OUT/ief.json"
```

The command replays the study inputs for May 30, 2007 through December 11, 2026. For a new staged pair, verify ZIP group membership, session keys, requested dates, IEF coverage, adjustment shape and terminal anchor before interpreting the output. The checker enforces those tests for paired ZIPs. A raw-only inventory leaves adjusted results null. Alternatively replace `--inventory` with `--marilux-snapshot` and an imported paired snapshot ID. A staged comparison grants no approval.

Use `--quotes` instead of the default JSON output to generate [secondary observations](P9_PRICE_EVIDENCE.md) for covered disputed closes. Preserve the earlier quote file and combine data rows under a single header in a new private file for `price_episodes --additional`. Two of the original 45 disagreements fall outside its flagged intervals. The comparison uses exact fractions and an inclusive half-cent match. Null matches indicate unavailable evidence and an empty list means neither side matched. No price is replaced and no portfolio is scored.
