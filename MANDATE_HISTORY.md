# Historical mandates and survivorship audit

## What changed

The SQLite event database records 22 dated changes across 19 US symbols. There are 23 evidence records because GBTC has an announcement and a later confirmation. The scope includes 12 leverage changes, five benchmark changes, one venue change, a reorganization and three Russia fund events. Issuer and filing links live with each record. The database is an audit aid. It does not certify continuous mandates, historical identifier continuity, execution prices or eligibility.

The archive at 304,038 responses contains 5,966 active and 3,079 delisted US listings in the provider ETF category. The table classifies listings by that snapshot label. Each row ends on December 31, 2025. Counts use the same checkpoint and the frozen archive calendar for each window.

| Start | Active at snapshot, priced at entry | Active retained | Delisted at snapshot, priced at entry | Delisted retained | Delisted raw histories ending early |
|---|---:|---:|---:|---:|---:|
| 2011 | 535 | 329 | 140 | 0 | 120 |
| 2016 | 841 | 611 | 131 | 0 | 119 |
| 2021 | 1,447 | 1,159 | 239 | 4 | 187 |
| 2025 | 2,567 | 2,324 | 166 | 33 | 72 |

In 2021–2025, the delisted share falls from 239/1,686 (14.2%) in the price-based entry cohort to 4/1,163 (0.34%) after full qualification. Of the 239, 187 have a last raw observation before the final session, 32 have another price defect, 16 have a complete price series but fail another check, and four qualify. Thirty had uninterrupted valid bars through an early final observation. Start by reconciling those 30 against issuer notices, last trading dates, successor shares and cash paid. Twelve of the 239 lack an ISIN. These counts overlap across windows.

The entry proxy requires one usable price bar per expected session for the runner's warm-up and opening close. A usable bar has positive consistent OHLC, positive adjusted close and positive volume. Prior-only counts stop before the opening session. Non-session rows, listing metadata, liquidity thresholds, return reconciliation and action coverage are outside the proxy. The entry close is observable only after the session. The audit does not use it as a trading signal. The retained group uses all original matrix gates and the proxy. An early end can reflect a provider gap, identifier change or liquidation. Population labels can reflect delistings after the study. Absent listings cannot be counted. The skew is measurable, but neither the sign nor size of its effect on performance is identified.

## Timing and exposure

Sixteen deduplicated runs contributed 27,120 selection slots. 921 picks preceded a tracked change, including 367 TFI and 359 SHM picks before June 2, 2025. This counts fills per event and includes repeated selections across overlapping windows. It does not measure independent trials or losses. Every matching run must reproduce its receipt before the aggregate is returned. The exposure command only observes the engine's schedule. It never filters trades using later knowledge.

Events record the first affected US trading session. An after-close change starts on the next session. History requests require the document date to precede the as-of date strictly. This conservative day-level rule excludes same-day publications. The query returns known changes in effect by the requested session, including both notices and confirmations where present. An empty response means no applicable evidence. A prior value is local to the stated change. Do not extrapolate either side indefinitely or use the current catalog as historical truth. UCO and SCO document benchmark targets, with a tracking disruption noted in the [issuer announcement](https://prod.proshares.com/press-releases/proshares-announces-benchmark-change-for-its-oil-etfs). GCC stays on identity hold across its reorganization.

RUSL illustrates why the final quote cannot stand in for proceeds. The archive shows ten zero-volume sessions after March 4, 2022 ending at $2.58. The issuer announced a move to cash on March 3. [OCC memo 50205](https://infomemo.theocc.com/infomemos?number=50205) reports a March 4 halt. [Memo 50204](https://infomemo.theocc.com/infomemos?number=50204) describes the formal trading cutoff and reports $2.46712 per share in liquidation. The positive-volume March 4 row does not establish an executable close. The audit keeps the source rows immutable and records the cash entitlement separately.

## Reproduce privately

Use the [instrument catalog](INSTRUMENT_CATALOG.md) and its matching database and quality snapshot. The audit takes an APFS clone and checks the tables, lineage, directory, matrix integrity and calendar. Choose one matrix per start year. Use a new private output path and keep all local data outside Git.

```sh
export PYTHONPATH=src
umask 077
set -C
HISTORY=$(python -B -m quantlab.mandate_history --folder "$FOLDER" build "$CATALOG")
python -B -m quantlab.mandate_history --folder "$FOLDER" history "$HISTORY" ERX 2020-04-01 --as-of 2020-03-31
python -B -m quantlab.mandate_history --folder "$FOLDER" exposure "$HISTORY" > "$PRIVATE/exposure.json"
python -B -m quantlab.survivorship --folder "$FOLDER" "$CATALOG" "$M15" "$M10" "$M5" "$M1" > "$PRIVATE/attrition.json"
```

Use the same activated Python environment throughout. Verify exit status before using redirected output. Preserve the original SQLite files, catalog and matrix IDs, frozen source, reports and code revision. The attrition digest uses canonical JSON without the report_sha256 field. To restore the previous behavior simply omit these optional audits. They do not modify the simulator or the saved results.
