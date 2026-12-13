# P9.3 · Corporate-action accounting

Compare two cash reinvestment assumptions for each fund in a single [EODHD snapshot](EODHD_HISTORY.md). The offline command replays the snapshot, checks the original [issuer files](HISTORY_EVENTS.md) and writes one JSON report to standard output. Use a new private output path.

```sh
umask 077
uv run --locked --offline python -m quantlab.action_accounting \
  --snapshot "$EODHD_SHA256" --issuer "$ISSUERS" \
  --start 2007-05-30 --through 2026-12-11 > "$PRIVATE_DIR/accounting.json"
```

Use completed XNYS closes for both endpoints. Every fund needs a full set of bars, matching EODHD dividend and split response windows and a reviewed issuer cash record. The report retains both input hashes, source flags, scoped action checks and differences at the original cash precision.

To reproduce an audit with partial evidence, add `--symbols IEF BIL` or the relevant subset. Each selected fund must occur once and belong to this snapshot. Omitted funds have no accounting result. Missing or malformed provider dates withhold payment timing.

## Read the evidence first

| `action_basis` | Meaning |
|---|---|
| `ISSUER_COVERED` | Issuer ledgers cover every interval and split terms agree. Check payment issues, cash differences and source flags separately. |
| `CONDITIONAL` | Assume no split only on dates with missing independent coverage and no known or reported split. Inspect `uncovered_split_intervals` and `first_uncovered_split`. |
| `BLOCKED` | A missing or suspect cash interval, provider-only cash, unsupported split or conflicting share terms prevent both paths. Inspect `first_blockers`. |

For the pilot, the State Street workbook supplies SPY and BIL payable dates. The iShares Distributions sheet supplies IEF payable dates. The report compares those dates with the original EODHD dividend responses by ex-date. A missing, conflicting or earlier-than-ex-date payment withholds the entire delayed path for that fund. Check `payment_issues` against the original announcement and preserve both versions until resolved. Amount differences remain open even when dates match. The issuer amount drives both paths.

## Trace the cash

Start with one share at the opening close and no prior entitlements. A distribution on the opening date is excluded. Use raw closes, new shares per old share and cash per new share. Exact fractions carry through all calculations.

- **Ex-date** reinvests cash immediately at that close. The daily growth factor equals the split ratio times the sum of closing price and distribution, divided by the prior close.
- **Payable date** recognizes a dollar receivable on the ex-date. Later splits leave its dollar value unchanged. Reinvest the proceeds at the first regular close on or after the payment date, after calculating any new entitlement. A payment beyond the endpoint stays in `pending_usd` and counts in closing value.

Both paths allow fractional shares and exclude tax, fees and interest. The payable-date close is a timing assumption. Broker availability and reinvestment prices can differ. Adjusted prices are used only for comparison.

Inspect `ledger.events` for splits, distributions, reinvestments and daily discrepancies above one basis point. Each daily gap is adjusted return minus ex-date return. The cumulative comparisons divide adjusted growth or delayed closing value by the corresponding ex-date growth or value and subtract one. A signed peak records the largest absolute gap, including differences that subsequently reverse. All fields ending in `_bp` use basis points.

Exit 2 means `REVIEW`, including conditional assumptions, evidence gaps, existing source issues or material drift. Exit 0 means `COMPARED` for this accounting check alone. Invalid inputs stop replay. Neither outcome qualifies a dataset or permits a portfolio study. For strict reconstruction that compounds only independently covered intervals, use [return reconstruction](RETURN_RECONSTRUCTION.md).
