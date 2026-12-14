# P14.4 · Which price disagreements matter when rebalancing?

**Diagnostic only · December 13, 2026.** Under the same ex-date cash and split assumptions as the [fixed-holdings check](CLOSE_UNCERTAINTY.md), the upper bound on ending wealth differences rises from **0.222868 bp** for buy and hold to **60.020579 bp** for monthly resets. At a reset, a disputed quote affects how much of each asset the investor can buy. Even a one-day difference can persist. Prioritize checking quotes on the first trading day of each month before investigating a monthly mandate.

**Review update.** Schema 1 allowed adjacent periods to use opposite quotes at the same reset. Its monthly ceiling of 120.174760 bp was conservative but loose. Schema 2 uses one closing quote per ETF per path at each reset. The buy-and-hold result is unchanged. The common-quote scenario for the two IEF dates also falls from 3.206012 to 1.603420 bp.

The table reports **conservative ceilings on differences** across price choices. No portfolio was scored. The bounds can combine conflicting worst cases across sleeves, dates and periods. They cannot rank strategies or establish that any observed difference reaches a ceiling. The [proposed Treasury study](PORTFOLIO_STUDY.md) remains buy and hold and requires its own release and approval.

| Schedule | Resets | Terminal relative, bp | Max drawdown, bp | Annualized volatility, bp | Cumulative turnover, bp | Sum of fee fractions, bp |
|---|---:|---:|---:|---:|---:|---:|
| Buy and hold | 0 | 0.222868 | 115.390931 | 43.009539 | 0 | 0 |
| Annual | 19 | 0.655934 | 115.831509 | 42.322502 | 1.088419 | 0.000545 |
| Quarterly | 78 | 1.137589 | 115.927499 | 42.160046 | 2.052123 | 0.001027 |
| Monthly | 235 | 60.020579 | 229.949645 | 103.581331 | 119.518026 | 0.059760 |

Each row uses 5 bp per dollar bought or sold. At 15 bp, the monthly turnover and fee ceilings become 119.637724 and 0.179457 bp. Both scenarios compare price choices **holding the fee rate fixed**. The wealth and risk bounds are uniform across these rates. The fee metric adds each reset's fees divided by its own pretrade wealth. It cannot estimate total dollars paid. Entry costs are identical across paths and cancel in the comparison.

## Which records have the greatest effect on the monthly ceiling?

Two IEF quotes, September 4 and November 1, 2007, were disputed on both a distribution date and a [monthly reset](P14_PRICES.md). If the two paths use a common quote on each of those dates, the monthly terminal ceiling falls from **60.020579 to 1.603420 bp**. This calculation holds the issuer cash fixed and leaves every other price choice open. An equal quote cancels in the mark and reinvestment ratios regardless of the common level. The calculation selects neither vendor and makes no claim about the true size of the price error. Do not extend this result to daily risk metrics or unresolved cash amounts.

## Reproduce offline

Use the existing three-fund EODHD pilot and issuer directory from [P13](P13_ACTIONS.md), and the staged paired SPY, IEF and BIL ZIP inventory from [the acquisition check](HISTORY_ACQUISITION.md). Set QL_HOME to the private archive root and OUT to a fresh private directory outside Git.

```sh
umask 077
uv run --locked --offline python -B -m quantlab.rebalance_uncertainty \
  --eodhd-snapshot "$EODHD_SHA256" --paired-inventory "$NEW_PRICE_INVENTORY" \
  --issuer "$ISSUERS" > "$OUT/rebalance-bounds.json"
```

Expect exit 2 with a complete JSON diagnostic and research authorization false. The command rechecks the action pilot, issuer evidence and staged pair. It reads 4,917 XNYS sessions from May 30, 2007 through December 11, 2026. The staged data remain unqualified. Review any capture flags and [unresolved corporate actions](P13_ACTIONS.md) separately.

## Why the bounds hold

Choose either raw close on each fund and day. Assume issuer cash reinvested on the ex-date, EODHD split terms and identical fully invested, long-only targets across paths. Reset at the first session close of each new calendar period, after distributions. Exclude delayed fills, adaptive targets, payment-date cash, taxes, nonlinear costs and changes in corporate actions.

1. Within a holding period use the [per-fund mark ratios](CLOSE_UNCERTAINTY.md#calculation) for equal starting capital. Let R be the largest across sleeves. Each pretrade sleeve in either path is at most R times the other. For marked holdings x, weights w and fee rate c, post-cost wealth v solves `v + c Σ |v wᵢ − xᵢ| = Σ xᵢ`. For c below one the residual strictly increases with v and decreases with each holding. The unique solution is monotone and homogeneous in x. Thus R also bounds the post-cost wealth ratio. A reset date ends one period and starts the next at the same close. Cash is counted once.
   - To bound terminal wealth, maximize the product of the sleeve ratios across periods. This relaxes the requirement that one portfolio must actually achieve these maxima. Keep one running maximum for each ETF that could bound the current period.
   - Let L and H be the two prices in order, and D the cash per share. At entry, each sleeve starts with a unit ratio of H/L. Mark it at the close with the factor (H + D)/(L + D). When continuing with the same sleeve, combine that close and the next opening as a single term (1 + D/L)/(1 + D/H). The price can cancel completely when D is zero.
   - At a reset, switching from sleeve j to sleeve k allows the closing factor on j and the opening ratio on k to vary independently. For each k, keep the largest of continuing with k and switching from any other sleeve. Only this maximum is carried into the next period. The [tests](tests/test_rebalance_uncertainty.py) enumerate all quote paths and sleeve sequences on a small panel and check the exact rounded ceiling.
2. Apply the [drawdown bound](CLOSE_UNCERTAINTY.md#calculation) to the resulting wealth ratios including common starting cash. For adjacent marks in one period the carried factor cancels. The ratio of daily gross returns is bounded by K, the product of the two local mark ratios. Use one as the opening ratio after each reset. Both gross returns are at most G, the largest split- and cash-inclusive growth factor using that day's higher price and the preceding lower price. Fees cannot increase G. The absolute daily gap is at most `G (1 − 1/K)`.
3. Centering a vector cannot increase its Euclidean norm. By the reverse triangle inequality, annualized sample volatility differs by at most the norm of the daily gaps times `sqrt(252 / (n − 1))` for n close-to-close intervals. Exclude entry. Round each gap and the root upward to a trillionth before formatting.
4. Normalize pretrade sleeves to weights p. With equal starting wealth, the pretrade sleeve ratios lie in [1/R, R]. Let m be their weighted mean with weights from the denominator path. The L1 distance equals the weighted mean absolute deviation from m divided by m. Convexity bounds this deviation by putting all mass at the endpoints with the same mean. For R greater than one the resulting bound is `2(R − m)(m − 1/R) / ((R − 1/R)m)`, largest at m = 1. Thus the distance is at most `2(R − 1)/(R + 1)`, including zero when R = 1. Gross turnover T solves `T = Σ |(1 − c T) wᵢ − pᵢ|`. By the triangle inequality T is at most `2/(1+c)` and the difference between turnovers is at most `2(R − 1)/((R + 1)(1 − c))`. Sum the smaller ceilings across resets, then multiply by c for the fee fraction bound.

The [tests](tests/test_rebalance_uncertainty.py) check all 64 synthetic quote paths across four schedules and three fee levels. They solve each reset by enumerating trade directions, including a reset with a simultaneous split and distribution. All reported ceilings round upward to a millionth of a basis point.
