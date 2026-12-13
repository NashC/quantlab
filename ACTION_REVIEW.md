# Reconstruct dividends and splits

Use a private [historical snapshot or staged delivery](HISTORY.md) and [independent evidence](HISTORY_EVENTS.md) for one ETF. The review covers consecutive XNYS closes from May 30, 2007 through the input cutoff. The first close supplies the starting balance. Run a read-only scan before saving a record.

```sh
export QL_HOME="$HOME/.quantlab"
uv run --locked --offline python -m quantlab action-review scan \
  --snapshot "$SNAPSHOT" --symbol IEF --events "$EVENTS"
uv run --locked --offline python -m quantlab action-review record \
  --snapshot "$SNAPSHOT" --symbol IEF --events "$EVENTS"
```

Use `--inventory "$INVENTORY"` in place of `--snapshot` for a staged delivery. Each review uses only prices and provider cash from that delivery. A cash CSV can expose discrepancies before both price files arrive. A missing or rejected bar prevents calculation of the affected return. A date with a reported payment and incomplete split coverage can support a conditional comparison under the explicit assumption of no simultaneous split. Known or reported splits preclude that assumption.

## Read the findings

Start with `open_dates`, `source_warnings` and `independent_events.issues`. The last two can explain a `FOLLOW_UP` status even if the dates list is empty. The `observations` table retains each action, finding and previously unresolved date. Fields give the prior session, reported and independent values, gaps in evidence, the original flags and the following returns in basis points.

| Field | Growth factor before subtracting one |
|---|---|
| `adjusted_bp` | Adjusted close divided by previous adjusted close |
| `price_only_bp` | Raw close divided by previous raw close |
| `split_only_bp` | New shares per old share × raw close divided by previous raw close |
| `economic_bp` | New shares per old share × (raw close + cash per new share) divided by previous raw close |
| `backward_bp` | New shares per old share × raw close divided by (previous raw close − cash per old share), undefined for a nonpositive denominator |

`within_one_bp` compares the unrounded growth factors to the observed adjusted growth. Multiple conventions can fit the same interval. For IEF on September 4, 2007, check whether adjusted growth fits price alone or incorporates the independently observed distribution. For SPY, inspect any backward-adjustment matches alongside the original economic-return flags. For BIL, verify the new-share basis on the reverse split. A diagnostic match preserves every existing qualification check.

## Follow a discrepancy across deliveries

`record` archives the validated independent record and all files it references in the private history object store. Save its `review_sha256`. To check the latest delivery, use the same ETF, provider, input type and action feed, with an equal or later cutoff and capture time.

```sh
uv run --locked --offline python -m quantlab action-review record \
  --snapshot "$NEXT_SNAPSHOT" --symbol IEF --events "$NEXT_EVENTS" --previous "$REVIEW_ID"
uv run --locked --offline python -m quantlab action-review replay "$NEXT_REVIEW_ID"
```

- `OPEN`, `CONTINUING` and `REOPENED` identify flagged dates across the selected chain.
- A previously reported payment or split that disappears from both feeds stays open as `disappeared_cash` or `disappeared_split`, even if the revised prices reconcile. Check the original notice and obtain corrected evidence. Use the same independent source throughout a chain.
- `UNVERIFIED` keeps a date open when inputs or independent confirmation are inadequate.
- `MATCHED` describes a clean observation. `RESOLVED` requires a previously tracked date, current adjacent prices, clear source checks and passing independent action checks for the whole interval.

Replay checks the exact bytes of every linked receipt, price input and independent document and rebuilds each result in order. Each receipt records its predecessor. Keep the chosen chain tip in the private review log. A reconciled action review covers only these checks. [Dataset qualification and approval](HISTORY_QUALIFICATION.md) remain separate.
