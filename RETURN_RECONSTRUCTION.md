# Reconstruct single-fund returns

Use one [historical snapshot or staged delivery](HISTORY.md) and one [independent action record](HISTORY_EVENTS.md). The offline command replays the originals, checks their hashes and prints private JSON. It never combines vintages, changes qualification, scores a portfolio or writes a research record.

```sh
umask 077
export QL_HOME="$HOME/.quantlab"
uv run --locked --offline python -m quantlab return-reconstruction \
  --snapshot "$SNAPSHOT" --symbol SPY --events "$ISSUER_DIR"
uv run --locked --offline python -m quantlab return-reconstruction \
  --inventory "$INVENTORY" --symbol IEF --events "$ISSUER_DIR"
```

The default interval starts at the May 30, 2007 close and ends at the capture cutoff. To isolate the [shorter split coverage](SPLIT_HISTORY.md), use the EODHD receipt directory from the restored weekly collection.

```sh
uv run --locked --offline python -m quantlab return-reconstruction \
  --snapshot "$SNAPSHOT" --symbol BIL --events "$WEEK" \
  --start 2025-12-12 --through 2026-12-11
```

Both boundaries must be completed XNYS closes within the capture. The opening close supplies the initial position. The first action date needed for this narrower check is December 15, 2025. A narrower comparison leaves the [proposed study window](PORTFOLIO_STUDY.md) unchanged.

## How to read the report

- **INCOMPLETE** means at least one interval lacks a usable raw pair, an adjusted comparison or supported actions. Check `first_missing` and `missing_intervals`. Multiple gaps can affect the same interval. A missing middle close removes both adjacent comparisons.
- **REVIEW** means the series can be compared but a source warning, a discrepancy or a cumulative difference requires review. For example, unknown retrieval timing remains visible even when every interval agrees.
- **COMPARED** means the reconstruction and its supporting checks found no outstanding issues in this window. The command exits 0 for this status and 2 for either follow-up status. Invalid inputs stop the command with exit 1. [Dataset qualification](HISTORY_QUALIFICATION.md) is separate.

The independent path starts with one share. At each subsequent close, apply the split as new shares per old share and reinvest all ex-date cash per new share at that raw close. For example, a reverse split from two shares to one, a $2 distribution per new share and a $198 raw close produce $100 of closing value per old share. Carry the fractional shares into the next session. This diagnostic models immediate ex-date reinvestment without tax or costs. It makes no claim about executable reinvestment on the payment date.

The calculation uses exact fractions until display. A missing or rejected raw close, unsupported or provisional action interval, suspicious gap in the cash schedule or contradiction of a known split prevents full compounding. Valid individual intervals still count in `reconstructed`. With complete raw prices and independent actions, `cumulative.economic_bp` can be measured even without adjusted prices. Adjusted comparisons require valid paired closes from the same delivery. The original Marilux OHLC bars and the terminal anchor are checked separately because a constant scaling error cancels from returns. Never add cash to adjusted growth.

| Field | Interpretation |
|---|---|
| `compared` | Covered adjacent returns compared to adjusted growth |
| `conditional_cash_intervals` and `conditional_compared` | Separate counts assuming no simultaneous split on a cash date without split coverage. Known or reported splits rule out this assumption. These intervals never enter cumulative growth. |
| `events[date].cash_sensitivity_bp` | Provider minus independent cash multiplied by the split ratio and divided by the prior raw close, in basis points. For a one-sided event this is the increment from including the known payment. The missing amount stays unknown. |
| `daily_gaps_over_one_bp` | Dates with an absolute adjusted minus economic return difference above 1 bp. Check the event assumption on each date. The maximum daily gap field excludes conditional comparisons. |
| `cumulative.adjusted_minus_economic_bp` | Difference between the two cumulative returns in basis points |
| `cumulative.relative_gap_bp` | Adjusted gross growth divided by reconstructed gross growth, minus one, in basis points. An absolute value above 1 bp triggers diagnostic review even if individual days fit. |
| `peak_relative_gap` | Largest absolute cumulative relative gap, with its sign and earliest date. Only the uninterrupted path from the opening close counts. A breach above 1 bp remains a finding even if the series subsequently converge. |

## Outstanding investigations on December 13, 2026

Across the 250-session comparison the largest cumulative relative gaps were +0.2648 bp for SPY on January 27, 2026 and +0.0804 bp for BIL on December 1, 2026. No adjusted IEF path is available for this comparison.

The shorter December 12, 2025 to December 11, 2026 check used Marilux prices and the separate EODHD weekly action receipt. Both funds have 250 comparable intervals. The largest absolute daily difference was 0.3895 bp for SPY and 0.0145 bp for BIL. Relative cumulative differences were +0.1641 bp and +0.0804 bp respectively. Both reports retain `REVIEW` because the original price retrieval times are unknown. [Cash precision differences](SPLIT_HISTORY.md) remain open. These figures measure agreement between inputs and exclude portfolio performance.

**SPY.** The five flagged intervals fit a prior-close discount to within 0.007 bp assuming no concurrent split. Each still exceeds 1 bp against cash reinvested at the ex-date close. A fit explains the observed convention without resolving the economic difference.

**IEF.** The staged delivery includes raw prices. It lacks the corresponding adjusted series. Eight cash differences are compatible with reported precision, each below 0.00035 bp of daily return under the same assumption. The absent September 4, 2007 provider row matters more. Including the issuer payment changes that interval by about 39.65 bp. The missing cash row alone cannot establish an omission from adjusted prices. Compare the August 31 and September 4 closes in one fresh paired delivery against the price-only, economic and backward scenarios. See the [secondary cross-check](PROVIDER_OPTIONS.md).

The separate [IEF receipt](SPLIT_HISTORY.md) supports reconstruction for the same 250 recent intervals. Use the shorter dates above with `--inventory "$INVENTORY" --symbol IEF --events "$IEF_RECEIPT"`. Every EODHD close and high matched the staged raw prices. One open and one low differed by $0.0001. Volume differed on 216 sessions by at most five shares. The report remains `INCOMPLETE` because it lacks the Marilux adjusted series. Keep the two providers separate.

**BIL.** The confirmed November 30, 2017 reverse split matches adjusted growth on that interval. Keep unsupported intervals open. The [action review](ACTION_REVIEW.md) tracks individual findings across deliveries.
