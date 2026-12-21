# Rotation sensitivity

## Frozen exploratory question

Does quarterly top-three rotation with a 252-session signal improve growth or drawdown over a full-universe equal-weight portfolio over 2017–2025? Compare against both holding the initial allocation and resetting at the same frequency. Report all results. The histories have been examined previously.

Use AGG, EEM, EFA, GLD, SPY and TLT, with BIL as the reserve. Classify EEM, EFA and SPY as equities so that a 70% cap can bind when all three rank highest. Start with $10,000 and charge 5 bp per dollar traded including entry. Use the [P61 execution rules](P61_ROTATION.md). The first comparison is the 252-session quarterly case regardless of other outcomes.

## Sensitivity and windows

In **Compare ETF rotation**, select **All six settings** to freeze the full grid before scoring. Cross 63, 126 and 252 sessions with monthly and quarterly resets. Keep dates, eligible funds, classifications, capitalization and charges constant. Inspect growth and drawdown gaps against both controls. An incomplete case blocks publication. Related trials on overlapping history cannot establish independent replication.

Choose full calendar years from 2011 through 2025. The data check includes enough prior sessions for the longest lookback. No automatic truncation is permitted. Existing undated rotation receipts retain their original 2017–2025 dates. Store the result ID and report checksum for replay and encrypted recovery.

## Recorded result

The primary case grew 5.99% annualized with 33.15% maximum drawdown. Equal quarterly reset grew 8.50% with 24.05% drawdown. Equal hold grew 9.21% with 23.91% drawdown. Retain the passive controls. Only one of six settings improved both measures against both controls. Selecting that setting after seeing the grid would require new evidence.

| Lookback | Monthly CAGR | Monthly max loss | Quarterly CAGR | Quarterly max loss |
|---|---:|---:|---:|---:|
| 63 | 8.64% | 27.32% | 5.81% | 31.72% |
| 126 | 7.24% | 23.80% | 7.53% | 24.46% |
| 252 | 9.92% | 23.15% | 5.99% | 33.15% |

All 18 wealth paths reconciled independently for annualized growth, volatility and daily drawdown. The archived result and report matched after restoration from the scheduled encrypted backup. Full integration of this follow-up branch is pending.
