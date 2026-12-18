# P28 · How much growth came with more equity?

[P27](P27_MULTI.md) found that its diversified portfolios had smaller drawdowns but finished with less wealth than monthly 80% SPY and 20% BIL. P28 asks how this trade-off changed as the equity share increased. It uses a previously reviewed period and a fixed list of surviving funds. It provides retrospective comparisons only.

## Five workstreams

| Workstream | Verification |
|---|---|
| P28.1 · Freeze the question | Pin the original P27 result, plan, bundle, exact targets, calendar and both cost levels. Reproduce P27 and the joint screen before calculating any P28 results. |
| P28.2 · Construct portfolios | Use five equity levels and two equity compositions. Independently verify the twelve complete target vectors including two additional controls. |
| P28.3 · Rebalance and audit | Reconcile daily holdings from raw price and action terms. Reproduce all six P27 control histories and summaries across both costs. |
| P28.4 · Measure participation | Compare wealth and drawdown, monthly up and down capture, stress periods and 252-session returns. Rebuild sign groups and ratios from daily net returns and check wealth gaps and drawdown relief against the ledgers. |
| P28.5 · Review and replay | Show every portfolio and cost, exact starting allocations in the receipt and rounded weights in the dashboard. Recompute the study before publishing a replay. |

## Portfolio design

Use 40%, 50%, 60%, 70% and 80% of total capital in equities. The SPY group puts the entire equity allocation in SPY. The Broad group divides it equally among SPY, IWM, EFA, EEM and VNQ. Treat listed real estate as equity. Keep 20% of total capital in BIL and split the remainder equally across AGG, TLT, TIP, LQD, GLD and DBC. The 80% portfolios have zero remaining diversifier allocation. All these funds have overlapping risks.

Reset at each month’s first trading close. The SPY 80% endpoint is the monthly P27 benchmark. Add the P27 equal-weight portfolio and the original buy-and-hold SPY/BIL account. The latter alone drifts without monthly trades. All accounts start at $10,000 on 2 January 2020 and finish on 31 December 2025. Existing holdings earn distributions and price changes through a trade date before execution. Charge 5 or 15 basis points per dollar of purchases and sales including entry. No terminal sale, taxes, leverage or further market impact.

## Read the results

- Within a group, compare increasing equity while decreasing the same six-fund diversifier allocation. Across groups the matched table subtracts Broad from SPY. A negative drawdown difference means a smaller loss for SPY. In the selection card, drawdown relief instead subtracts the selection’s loss from the benchmark loss.
- The chart shows final wealth versus maximum daily drawdown on common axes. A positive wealth gap or drawdown relief favors the selected account relative to monthly 80/20. No account is chosen for its performance.
- For each cost, identify months when the monthly 80/20 benchmark rose and fell. Divide the sum of a portfolio’s monthly returns in each set by the corresponding benchmark sum. These are arithmetic capture ratios. Flat benchmark months within 10⁻⁴⁰ of zero are excluded. An empty group has undefined capture. Negative downside capture means the portfolio gained on average in falling benchmark months.
- Stress periods use the preceding close or starting cash, resetting only the drawdown peak. Worst rolling periods use overlapping 252-session intervals. They share dates and cannot be counted as independent experiments.

## Reproduce locally

Use a clean checkout, a private P27 library and the original P27 result digest. Include the same `--out PATH` at each step if using a custom library.

```sh
umask 077
equity() { uv run --offline --locked python -IB -m quantlab explore equity "$@"; }
equity freeze --multi-sha256 "$P27"
# Set PLAN to the printed plan digest
equity run --sha256 "$PLAN"
# Set RESULT to the printed result digest
equity replay --sha256 "$RESULT"
```

Retain the plan and result under `equity`, the P27 receipts under `multi` and the three original bundle files under `pins`. The first run requires the original clean revision. Local replay and encrypted recovery are separate checks.

## Verify encrypted recovery

Set REPORT to the original HTML digest. Use a new private proof path outside the library and Git after the encrypted backup covers the entire study.

```sh
umask 077
uv run --offline --locked python -IB collector/backup/audit_strategy.py \
  --equity --sha256 "$RESULT" --saved-report-sha256 "$REPORT" \
  --out "$WORK/equity-restore.json"
```

The verifier restores the two plan/result pairs and the three ETF pin files from one checkpoint. Compare the plan, result, bundle, P27 identity, targets and 24 ledger hashes with the original. Check saved and rebuilt HTML digests separately for the same presentation revision.
