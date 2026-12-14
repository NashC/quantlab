# P12.3 · Checking IEF’s September 2007 distribution

In the [paired follow-up](#paired-follow-up), the adjusted return was within 0.0063 bp of the price-only return. The original raw-only analysis remains below for comparison.

## Initial review

**December 13, 2026 · REVIEW.** All 45 disputed IEF closes match a second published series on the EODHD side within half a cent. None match staged Marilux. The public history also shows an adjustment consistent with a September 4 distribution. Keep the raw inputs and [study block](P11_EVIDENCE.md) intact. Source lineage and listing-venue evidence remain open.

**Evening update.** The [new paired export](CLOSE_UNCERTAINTY.md) shows −16.6327 bp for IEF on September 4, 2007. It is within 0.0063 bp of the price-only return, 39.7338 bp below the predicted backward adjustment. This supports the missing-distribution explanation. The tables below preserve the earlier raw-only staging run for reproducibility.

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

### Distinguish reinvestment from backward adjustment

[Marilux’s IEF documentation](https://marilux.dev/en/data/IEF/) says it discounts prior prices by one minus cash divided by the prior close. That predicts a gross return of `close / (prior_close − cash)`. Reinvesting the distribution at the ex-date close instead gives `(close + cash) / prior_close`. These two calculations can differ even with the same distribution. Schema 2 adds `backward_adjustment_bp` and `adjusted_minus_backward_bp` for every feed. An absent adjusted observation leaves the residual null.

| Series | Predicted backward adjustment, bp | Reported adjusted minus prediction, bp |
|---|---:|---:|
| Yahoo archive | −18.6616 | +0.0522 |
| EODHD | −18.6618 | −0.0107 |
| Staged Marilux | +23.1011 | Unavailable |

## Paired follow-up

The original three-fund ZIPs through December 11 supply both prices for the same sessions. The adjusted IEF move on September 4, 2007 was **−16.6327 bp**.

| Assumption | Expected return, bp | Adjusted minus expected, bp |
|---|---:|---:|
| Price only | −16.6389 | +0.0062 |
| Reinvest issuer cash at the close | +23.0095 | −39.6422 |
| Discount the prior close | +23.1011 | −39.7338 |

The $0.35 difference in raw closes nearly offsets the distribution. The new IEF raw CSV is byte-identical to the previously staged one. The paired adjustment differs from the price-only return by +0.0062 bp. Under the no-simultaneous-split assumption, only the price-only scenario fits within one basis point. This is consistent with an omitted adjustment. It cannot establish the underlying trade or justify correcting either source.

## Offline replay

Keep the original [IEF.csv member](https://www.kaggle.com/api/v1/datasets/download/jacksoncrow/stock-market-dataset/etfs%2FIEF.csv) in private storage with its retrieval time. Its SHA-256 is `fb1935f038495d9c05224882b52cc66b419d7b1ff78f91e01651c84a6cb866e0`. The member contains no ticker column. The [checker](src/quantlab/ief_evidence.py) rejects every other digest and makes no network requests.

Use the EODHD pilot from the [P11 brief](P11_EVIDENCE.md). Select the paired SPY, IEF and BIL inventory through December 11 with [history-acquire inventory](HISTORY_ACQUISITION.md#check-the-shared-inventory). The earlier five-fund delivery contains raw prices only. Choose a fresh private output directory for each run.

```sh
umask 077
uv run --locked --offline python -B -m quantlab.ief_evidence \
  --home "$QL_HOME" --eodhd-snapshot "$EODHD_SHA256" \
  --inventory "$MARILUX_INVENTORY_SHA256" --public "$INPUT/IEF.csv" \
  > "$OUT/ief.json"
```

The command replays the study inputs for May 30, 2007 through December 11, 2026. For a new staged pair, verify ZIP group membership, session keys, requested dates, IEF coverage, adjustment shape and terminal anchor before interpreting the output. The checker enforces those tests for paired ZIPs. A raw-only inventory leaves adjusted results null. Alternatively replace `--inventory` with `--marilux-snapshot` and a paired snapshot ID. The checker reopens both original daily ZIPs and applies the same checks to the imported pair, including the adjusted OHLC fields omitted from the normalized panel. To reproduce the original schema 1 JSON exactly, use commit `f5dbcab`. A staged comparison grants no approval.

Use `--quotes` instead of the default JSON output to generate [secondary observations](P9_PRICE_EVIDENCE.md) for covered disputed closes. Preserve the earlier quote file and combine data rows under a single header in a new private file for `price_episodes --additional`. Two of the original 45 disagreements fall outside its flagged intervals. The comparison uses exact fractions and an inclusive half-cent match. Null matches indicate unavailable evidence and an empty list means neither side matched. No price is replaced and no portfolio is scored.
