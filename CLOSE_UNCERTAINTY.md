# Which disputed ETF closes can change ending value?

**December 13, 2026 · Study blocked.** The offline [Treasury study preflight](MARKET_STUDY.md) still blocks all three funds. The individual, combined and recent-window research checks reproduced the previous six blocked reports. No portfolio was scored, no data was released and the [qualification policy](RESEARCH_POLICY.md) is unchanged.

Across 4,917 closes per fund from May 30, 2007 through December 11, 2026, **five of 268 disputed closes** can affect ending value under the ex-date reinvestment assumptions below. The rest can change interim values, daily returns and drawdowns. All three funds agree at both endpoints.

| Fund | Different raw closes | Disputed reinvestment dates | Widest interim spread, bp | Terminal spread, bp |
|---|---:|---|---:|---:|
| BIL | 0 | None | 0 | 0 |
| IEF | 45 | 2007-09-04 and 2007-11-01 | 41.984521 on 2008-10-21 | 0.222868 |
| SPY | 223 | 2010-06-18, 2011-09-16 and 2015-12-18 | 74.168256 on 2009-06-12 | 0.001086 |

For **any fixed long-only mix** of the three funds, feed choice under this model changes terminal value by at most 0.222868 bp relative to the lower value. That says little about risk estimates. The conservative bound on a change in maximum drawdown is 115.390931 bp, or about 1.15 percentage points. This is a ceiling, not an observed drawdown difference. Neither bound applies to periodic trading, signal rules, payment-date reinvestment, alternative action terms or vendor-adjusted prices.

The [dividend-date evidence review](DIVIDEND_CLOSES.md) finds three SPY differences below cent precision and two IEF closes supported by secondary sources. The [study acceptance report](STUDY_ACCEPTANCE.md) separates the ending-value and drawdown tests.

## New paired capture after the December 13 allowance reset

The two original three-fund ZIPs passed the acquisition scan. Both cover all 5,852 requested sessions for SPY and IEF and 4,917 for BIL through December 11. Over the common study window they reproduce the disputed raw-close counts and conditional bounds above. The adjustment comparison below uses each fund's own Marilux raw path, reported EODHD split terms and issuer cash. The previous report used a raw-only staging record for IEF.

| Fund | Daily return intervals | Backward adjustment gaps over 1 bp | Largest absolute gap on other days, bp |
|---|---:|---:|---:|
| BIL | 4,916 | 0 | 0.013436 |
| IEF | 4,916 | 1 | 0.019548 |
| SPY | 4,916 | 0 | 0.017511 |

**September 4, 2007 is the only exception.** IEF's Marilux adjusted move is −16.6327 bp against a raw move of −16.6389 bp. The difference is just 0.0063 bp or less. Including the issuer distribution on the same raw prices gives +23.0095 bp under reinvestment and +23.1011 bp under backward adjustment. The latter misses the reported adjusted move by 39.7338 bp. This supports a missing adjustment on that date. The separate raw-close dispute partially offsets its effect in a direct comparison to EODHD. See the [independent price comparison](P12_PRICES.md). Preserve the originals. Applying the cash to the disputed Marilux close alone could produce the wrong direction.

The two changes have opposite signs. Starting from EODHD's reinvested return of −18.5878 bp, switching to Marilux closes with identical issuer cash adds **41.597338 bp**. Omitting the cash on the Marilux path subtracts **39.648443 bp**. The net difference is only **+1.948895 bp**. This compares two constructed daily returns. The actual Marilux adjusted move differs slightly from the price-only calculation. A tolerance applied only to the net difference can miss both discrepancies.

For every study session, both BIL volume series reconcile within one share after allowing for the November 2017 reverse split. Before that date the raw share count is twice the adjusted number, within rounding. All SPY and IEF raw volumes agree with their own adjusted volumes within one share. This check concerns units. Vendor volume discrepancies remain open.

## Earlier evidence and remaining work

1. Resolve both the IEF close and the adjustment on **September 4, 2007**. Using the EODHD close throughout, including versus omitting the issuer's payment changes ending value by **39.880694 bp** relative to omission. The [earlier 39.65 bp figure](P11_EVIDENCE.md) measures a daily return difference against the previous close. Here the denominator is the ex-date close.
2. Keep the [new paired capture](HISTORY_ACQUISITION.md) separate from older inputs. Prioritize the remaining four disputed ex-dates and the quoted interim extremes.
3. Keep [SPY split coverage](P12_ISSUER.md), price discrepancies and cash exceptions open. On identical EODHD raw closes, replacing all issuer cash with EODHD cash changes terminal values by just 0.016357 bp for BIL, 0.003274 bp for IEF and 0.000244 bp for SPY. These are net differences. Small net effects can mask offsets.

On the five previously available adjusted series, the largest absolute daily difference from backward discounting was 0.019042 bp. The largest difference from ex-date reinvestment was 2.516894 bp on SPY. These comparisons use each feed's own raw series with issuer cash and assumed EODHD split terms. A close fit cannot prove those terms.

## Calculation

The [diagnostic](src/quantlab/close_uncertainty.py) replays qualification and reports its blockers independently. For the price bounds, choose either raw close on each session independently. Hold issuer cash and the share basis fixed across paths. Assume fractional holdings with all distributions reinvested at the ex-date close. A common split factor cancels in the ratio of values. The opening close fixes units and earns no distribution.

* Let low and high be the two closes in order. Start the ratio of maximum to minimum units at opening high divided by opening low. On each later day multiply that ratio by (high + cash) / (low + cash) to bound the day's mark.
* Carry forward the previous unit ratio multiplied by (1 + cash / low) / (1 + cash / high). The ratio stays unchanged on ordinary days. The current mark and the future unit count can have different maximizing quotes.
* At each close, any sum with the same nonnegative starting allocations has an upper-to-lower ratio bounded by the largest individual ratio. For a pair of distinct dates, the trough-to-peak ratio can change by at most the product of their two bounds. Calling the largest such product K, loss clipped at zero can differ by at most 1 − 1/K. Taking a maximum across dates preserves the bound. The pre-entry cash ratio is one.
* Display spreads as 10,000 × (ratio − 1). The drawdown bound is an absolute difference times 10,000. Calculations use rational arithmetic and round upper bounds up to one millionth of a basis point. The [tests](tests/test_close_uncertainty.py) enumerate all 32 choices in a five-session panel with simultaneous split and cash.

## Offline replay

Use the same snapshot, reference, inventory and issuer folder as the [three-source review](P11_EVIDENCE.md). Use a new private output file outside Git. The diagnostic calls no providers and does not alter the archive.

```sh
umask 077
uv run --locked --offline python -B -m quantlab.close_uncertainty \
  --home "$QL_HOME" --snapshot "$MARILUX_SHA256" --reference "$EODHD_SHA256" \
  --inventory "$MARILUX_INVENTORY_SHA256" --events "$ISSUERS" > "$PRIVATE_DIR/bounds.json"
```

Expect exit 2 and a complete report with `qualification_status=BLOCKED` for these inputs. A processing failure without a report leaves diagnostics unavailable. Even a future passing research check supplies no study approval here. The [registration and release requirements](MARKET_STUDY.md) remain separate.

To replay the newer staging diagnostic, add `--paired-inventory "$NEW_PRICE_INVENTORY"` while keeping the earlier dividend inventory. The two ZIPs supply all three price pairs. The qualification status and blockers describe the selected snapshot. The staged comparison always exits 2 and cannot grant a release. Schema 3 marks the staged pair unqualified and adds signed daily effects for missing distributions. These effects round to the nearest millionth of a basis point. The bounds still round upward.

## Tighter drawdown check for one fund

Schema 4 adds `single_fund_drawdown_change_bound_bp` to each fund without changing the general portfolio ceiling. The offline replay gives **0.000000 bp** for each of BIL, IEF and SPY, conditional on the same ex-date reinvestment, cash and split terms. Comparing only the two complete vendor paths would miss combinations of disputed quotes. The check bounds every combination and reports only the possible change in maximum drawdown.

Express the running peak as its dollar value divided by shares held after reinvestment. Start at the opening quote. At each later close divide that prior peak per share by the new-to-old split ratio to obtain P. For price C and cash D per new share, the loss is the positive part of `1 − (C + D) / P`. The next peak per share is `max(C, P × C / (C + D))`. This update increases with both P and C. Carry the smallest and largest possible peaks using the lower and higher closing quotes respectively. A high current price with the smaller prior peak bounds today's loss from below. A low price with the larger peak bounds it from above. The difference between the two running maximum losses bounds the change in worst drawdown. The five-session test enumerates all 32 paths with cash and a reverse split.

A mixed portfolio can peak on a different date from any constituent. Its uncertainty cannot be inferred by averaging the three individual bounds.

## Cash amounts and split evidence

Schema 5 retains the net EODHD comparison and adds `cash_comparison` for EODHD and the staged Marilux distribution file separately. For each matched ex-date, divide the EODHD close plus the larger amount by the same close plus the smaller amount. Multiply those exact ratios, subtract one and convert to basis points, rounding upward. This bounds the relative spread from choosing either amount on each matched day, including errors that cancel in a net comparison. Missing dates have separate omission scenarios. Review [the observed differences](STUDY_ACCEPTANCE.md#separate-amount-discrepancies-from-absent-cash) with the relevant prices and provenance.

Every issuer-covered split interval is checked against the assumed EODHD terms, including dates with no reported action. A disagreement stops the calculation. Uncovered or provisional sessions remain in `issuer_split_gaps`. This calculation uses only the specified issuer folder.
