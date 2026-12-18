# P26 · Could one decision each January match the forecast?

[P25](P25_ALLOCATIONS.md) identified weights in hindsight. P26 asks whether a rule using three completed years could have chosen a competitive weight before the next year began. The comparison covers all four original ETFs. The design follows review of P25, so even the later years are previously seen. This is a test of historical decision mechanics.

## Workstreams

| Workstream | Checks |
|---|---|
| P26.1 · Freeze and replay | Pin the P25 result and plan, P24 forecasts, P18 source, years, costs, schedule, tie rule and controls. Reproduce P25 before scoring. |
| P26.2 · January decisions | Verify the 48 training ledger hashes at 5 bp. Rebuild every eligible set from daily balances independently of the rolling summary. |
| P26.3 · Execution | Run four continuous accounts per ETF at both costs. Check trades, raw closes, ex-date distributions, splits and balances. |
| P26.4 · Results | Compare net growth and daily drawdown to three controls. Link calendar returns to terminal wealth and reconcile costs. |
| P26.5 · Dashboard | Display all 24 choices, rejected alternatives through the eligible sets, 32 account hashes and six calendar years. Replay from the frozen receipts before replacing the private page. |

## Decision rule

For each of SPY, QQQ, GLD and EFA, use the prior three complete calendar years of the P25 5 bp accounts. At the end of December 2019, for example, use January 2017 through December 2019 for the first January 2020 fill. The last choice uses 2022–2024. The previous close supplies the opening balance for later windows. Holdings carry forward and the drawdown peak resets. The first training window starts with the original $10,000 before entry costs.

Consider the nine ETF weights from 0% to 80% in ten-point steps. Keep those whose maximum daily drawdown magnitude was at most that of the P24 recent-weight forecast, allowing 10⁻⁴⁰ for numerical equality. Choose the highest eligible exposure. Record an explicit fallback to 0% if none qualifies. The rule ignores growth, outcome labels, full-period winners and later windows. It does not assume that drawdown increases with weight. A historical loss threshold cannot guarantee future protection.

## Scoring

Begin each account with $10,000 at the first trading close of January 2020. Hold the remaining weight in BIL. At the first trading close of each month, the previous holdings earn the day’s return before any trades. Carry holdings through year boundaries. Finish at the last close of December 2025 without a terminal sale. Each purchase and sale, including entry, costs 5 bp in the primary case and 15 bp in the stress case. Both cases use the same 24 choices.

| Account | Mandate |
|---|---|
| Annual | Set the new target each January and rebalance to it monthly. |
| First choice | Keep the January 2020 target and rebalance monthly. This isolates the effect of subsequent changes. |
| Forecast | Use P24’s recent-weight estimate and 80% cap monthly. |
| Hold 80/20 | Buy 80% ETF and 20% BIL once. Allow drift. |

The primary comparison asks whether Annual matched or beat Forecast on both ending wealth and maximum drawdown at both trading costs. A tie counts as a match. As in P25, classify differences within 10⁻⁴⁰ of zero as ties. The other comparisons show the cost of updating and the opportunity cost versus passive holding. Positive gaps favor Annual. The dashboard shows dollar differences in final wealth and percentage points of drawdown relief. Each calendar year resets the peak for that row only. Full-period drawdown includes losses across year boundaries.

Annual and First choice must coincide in 2020. This leaves five annual updates, overlapping training samples and a common reserve holding. The ETFs survived the study period. No result changes the original P25 record, creates unseen evidence or authorizes trading.

## Review the effect of updates

The dashboard isolates changes from the first target. It marks each account’s worst drawdown date and counts years with milder or deeper losses after the shared 2020 period. A common early loss can mask differences in subsequent years. The counts are descriptive and do not alter the frozen comparison. A separate daily calculation compounds net returns and verifies all full-period and yearly growth gaps, losses and outcomes.

## Reproduce locally

Use a clean checkout and a private library with the original P25 chain. Set P25 to the separately retained P25 result digest. For a custom library, add the same `--out PATH` to each step.

```sh
umask 077
annual() { uv run --offline --locked python -IB -m quantlab explore annual "$@"; }
annual freeze --allocation-sha256 "$P25"
# Set PLAN to the printed plan digest
annual run --sha256 "$PLAN"
# Set RESULT to the printed result digest
annual replay --sha256 "$RESULT"
```

The private `annual` directory holds both JSON receipts and the offline page. The original run requires the freeze revision. A replay on a later clean revision must reproduce the numerical receipt exactly. Local replay and encrypted recovery are separate checks.

## Verify encrypted recovery

After the encrypted research backup captures the P26 result and page, set REPORT to the original report digest and WORK to a private directory outside the library and Git.

```sh
umask 077
uv run --offline --locked python -IB collector/backup/audit_strategy.py \
  --annual --sha256 "$RESULT" --saved-report-sha256 "$REPORT" \
  --out "$WORK/annual-restore.json"
```

The verifier restores 28 files from a single snapshot, including seven plan and result pairs and the protected P18 inputs. It records four decision-list hashes, eight comparison hashes and all 32 account hashes. Check both the archived page and the rebuilt page against REPORT at the same rendering revision.
