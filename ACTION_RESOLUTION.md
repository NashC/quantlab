# Investigate adjustment differences

Start with the full `review_sha256` from [a recorded action review](ACTION_REVIEW.md). Each command replays the selected review and every predecessor from the original archived evidence. It writes a report to standard output and leaves all inputs, reviews and qualification results untouched. Keep reports private.

```sh
export QL_HOME="$HOME/.quantlab"
uv run --locked --offline python -m quantlab action-resolution "$REVIEW_ID" --format markdown
uv run --locked --offline python -m quantlab action-resolution "$REVIEW_ID"
```

## Read the investigation queue

1. Check source warnings, independent issues and any flags outside the observed return dates. An empty dated queue can still require follow-up.
2. Review `outstanding` in order. Dates with explicit flags come first, followed by unverified dates. Each date counts once. Multiple flags can describe the same event. The last entry in `cases[date]` gives the current assessment and next steps.
3. Check the original amounts, split terms and adjacent prices in the linked review. For cash differences, confirm the share basis, ex-date, cash components and reporting precision. A difference within half a unit of the coarser displayed decimal precision is compatible with rounding. This includes ties and does not establish the source's rule. A one-sided date requires confirmation of the actual payment.
4. For new evidence, run `action-review record` with `--previous "$REVIEW_ID"` and rerun the commands above with the new ID. Use the same ETF and feeds. The timeline includes the last clean observation before a dispute, when available. Reopened dates return to the queue. An event that disappears from both feeds stays flagged even when revised prices agree.

## Check revisions between deliveries

The `revisions` list compares reported and independent amounts and split ratios from consecutive reviews. It retains numeric changes even when the two sources agree both times. Formatting changes are ignored. Missing values have no numeric delta. The outstanding queue tracks unresolved findings separately.

When both reviews provide covered adjacent returns, `independent_terms_effect_bp` measures the change in reconstructed return from replacing the prior independent cash and split terms with the newer ones. Both calculations use the newer pair of raw closes. This isolates the effect of the revised terms. A missing effect stays unavailable. Check original documents before attributing a change to an error.

## Interpret the impact

The JSON report retains original flags, the input and evidence IDs for each review, and signed gaps computed from exact fractions before display rounding. All figures describe one adjacent interval in a single delivery. They cannot be summed into a portfolio return.

| Field | Interpretation |
|---|---|
| `cash.difference_usd` | Reported minus independent cash in USD per post-event share, when both amounts exist |
| `impact.cash_difference_bp` | The same difference times new shares per old share, divided by the previous raw close and scaled by 10,000 |
| `impact.one_sided_cash_bp` | Gross impact of including the single observed amount on that share basis. The missing source remains unknown |
| `impact.adjusted_minus_economic_bp` | Adjusted growth minus reconstructed growth with the independent split and cash scenario, in basis points |
| `impact.adjusted_minus_backward_bp` | Adjusted growth minus growth using the discounted prior close, in basis points |
| `impact.backward_factor_gap_bp` | Backward growth divided by adjusted growth, minus one, in basis points. This relative factor check differs from the absolute growth comparison |

An unavailable reconstruction gives `impact: null`. A nonpositive discounted prior close leaves both backward measures undefined. If an independent ledger covers an interval but omits a disputed payment or split, its scenario excludes that event. Conditional reconstructions explicitly assume no simultaneous split. Source warnings and provisional evidence still apply.

The adjustment fit uses the [review's one-basis-point comparison](ACTION_REVIEW.md#read-the-findings). Without a split, split-only and raw price growth coincide. Without cash, both cash conventions coincide with split-only growth. After removing these redundant labels, `multiple_fits` means the alternatives cannot be distinguished at that tolerance. A backward fit can explain a return discrepancy while the economic gap remains open. Only the replayed review determines resolution. [Dataset qualification](HISTORY_QUALIFICATION.md) and study approval remain separate.
