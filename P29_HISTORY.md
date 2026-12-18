# P29 · Did the equity mix matter across periods?

[P28](P28_EQUITY.md) compared SPY with a broader equity basket on six years of previously seen returns. P29 holds the funds, weights and costs fixed and extends the comparison back to January 2008. The earlier years provide a historical check. This remains exploratory because the universe contains surviving funds and the comparisons were chosen after reviewing P28.

## The five checks

| Workstream | Evidence |
|---|---|
| P29.1 · Coverage | Reopen the same P27 archive through its P28 receipt. Require all 12 ETFs on all 4,529 XNYS closes from 2 January 2008 to 31 December 2025. A blocker stops the study without dropping a fund or shortening the window. Freeze the question and reproduce P28 before calculating P29. |
| P29.2 · Accounts | Start each of the twelve P28 accounts with $10,000. Pay 5 or 15 bp per dollar bought or sold, including entry. Reconcile raw closes, splits, distributions, positions, fees and trades each day. |
| P29.3 · Risk and participation | Audit 216 months of arithmetic capture relative to monthly 80% SPY and 20% BIL. Check each rolling 252-session return, retain the worst and show calendar 2008, 2020 Q1, 2022 and 2025 Q2 separately. |
| P29.4 · Periods | Link 18 calendar years and two intervals, 2008–2019 and 2020–2025, back to the full result. Recompute returns and peak losses independently from daily net changes. Cross-check annual stress windows, annualized growth and the dates of the deepest loss and recovery. |
| P29.5 · Review and replay | Compare the same five equity weights across periods and costs in an offline report. Rebuild all three studies from a single encrypted checkpoint and compare all 24 P29 ledger hashes. |

## Interpretation

The SPY group puts 40%, 50%, 60%, 70% or 80% of capital into SPY. Broad divides that same amount equally among SPY, IWM, EFA, EEM and VNQ. Each pair keeps 20% in BIL and allocates the remainder equally to AGG, TLT, TIP, LQD, GLD and DBC. The other accounts hold the P27 equal allocation or buy 80% SPY and 20% BIL once. All except buy-and-hold reset at the first monthly close after earning the prior holdings’ return. No taxes or final sale.

The dashboard compares cumulative net returns and peak-to-trough losses in percentage points. SPY lead subtracts Broad’s return from SPY’s. SPY loss relief subtracts SPY’s drawdown from Broad’s. Positive numbers favor SPY on either measure. Compare returns over the same dates. Use the full-history CAGR for annualized growth.

Each interval starts at the preceding close or original cash. Only the drawdown peak resets. Holdings carry through 2020, so that slice includes the first session’s change on old positions and pays only for actual trades. P28 enters from cash at that close. The two studies overlap and cannot count as independent trials.

## Reproduction

Run these steps in a clean research checkout with the original P28 library. Use the P28 result hash as `P28`, then set `PLAN` and `RESULT` from the respective outputs. Use the same optional `--out PATH` throughout for a custom library.

```sh
umask 077
uv run --offline --locked python -IB -m quantlab explore history freeze --equity-sha256 "$P28"
uv run --offline --locked python -IB -m quantlab explore history run --sha256 "$PLAN"
uv run --offline --locked python -IB -m quantlab explore history replay --sha256 "$RESULT"
```

Keep the first run’s HTML digest as `REPORT`. After the research backup covers the new results, choose a new private proof file outside Git and the library.

```sh
uv run --offline --locked python -IB collector/backup/audit_strategy.py \
  --history --sha256 "$RESULT" --saved-report-sha256 "$REPORT" --out "$WORK/history-restore.json"
```

Check the three original pin files and six plan/result receipts, the 24 ledger hashes and both saved and regenerated dashboard digests. No provider calls or live database are required.
