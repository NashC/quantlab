# P11.4 · Verify the first two daily deliveries

**December 13, 2026 · Waiting for the first two scheduled sessions.** The Pi export matched the encrypted Mac restore. The warehouse reproduced the weekly receipt with 476 bars, 14 actions and six sources. Both pages and the alert monitor agreed after the scheduled refresh. A check just before the refresh showed stale pages. The unchanged snapshot matched both pages after 14:45 New York time.

The two Pi timers and the export socket were active and enabled. The Mac backup, monitor and warehouse agents each had a successful last exit. The installed Mac investigation code initially predated the withdrawn-payment fix in `6deb492`. A removed extra payment could appear to fall outside the comparison window. The updated copy matched the fix on recheck. Replaying the refreshed warehouse reproduced 13 tracked observations across the original SPY/BIL comparison. This count includes observations retained for follow-up even when below the review threshold.

## What to verify

Use [the private delivery command](market/README.md#verify-delivery-from-the-pi) with `--compare-pi` after each scheduled backup, monitor and page refresh. Keep each report separately. Check the actual service timestamps in addition to the receipts. A successful process can exit without collecting any data.

```sh
ssh -o BatchMode=yes nash@pi5.local 'systemctl show quantlab-eodhd-daily.timer quantlab-eodhd-actions.timer quantlab-eodhd-daily.service quantlab-eodhd-actions.service quantlab-export.socket -p Id -p ActiveState -p UnitFileState -p LastTriggerUSec -p NextElapseUSecRealtime -p Result -p ExecMainStartTimestamp -p ExecMainExitTimestamp -p ExecMainStatus'
```

| New York session | Evidence required |
|---|---|
| Monday, December 14 | After 18:15, match the first complete primary receipt with 14 sources, ten symbols and the UTC charges. Check the 18:20 supplement for IEF, its receipt hash and the two separately charged endpoints. Expect `WAITING` for revision evidence. |
| Tuesday, December 15 | Match all 14 comparisons to Monday and confirm Monday's original rows still replay. Expect QQQ if IEF completed on Monday. Check the live export, snapshot, warehouse, monitor and both pages together before claiming `VERIFIED`. |

The first two dates come from the pinned exchange calendar and activation marker. They stay fixed after a miss. In `launch_sessions`, `compared_changes` is null for a baseline, missing receipt or incomplete comparison. Zero means all 14 comparisons ran and found no changed fields. A later complete pair can establish `revisions_verified` across a gap while `launch_comparison_verified` stays false and commissioning requires attention. A failed supplement remains visible independently.

The verifier validates the pinned calendar and includes `daily_receipt_sha256` in each supplemental record. The command center checks session dates against the exchange calendar and verifies that each supplement names the same primary receipt and follows its completion. It checks the 18:15 New York opening and 23:50 UTC deadline and rejects baseline revision counts. A future receipt cannot substantiate an earlier observation. It replays the entire discrepancy history from the restored responses against the original pinned reference and checks the result against the published manifest. Keep `export_sha256`, `snapshot`, `manifest` and `comparison_sha256` with the private report. Resolve any mismatch before relying on the delivery. The check makes no provider requests and grants no historical study approval.
