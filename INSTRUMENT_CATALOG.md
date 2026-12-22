# US instrument catalog

Use this private, offline screening tool alongside the archive runner. It covers addressable US directory entries labeled ETF by the provider, including delisted listings. Each classification applies to a directory snapshot. Neither a listing name nor a current issuer mandate establishes historical membership or past leverage. Keep historical eligibility, trading liquidity and corporate action checks in force.

## Build and inspect

Use the research checkout and its Python environment. The default private location is the studio's `instrument-catalogs` folder. The builder takes a temporary APFS clone and checks the DuckDB projection, matching quality snapshot, table checks and receipt lineage. It never writes to the archive. If the checkpoint has advanced, use an independently retained matching pair with `build --database PATH --quality PATH`. Do not combine vintages.

```sh
export PYTHONPATH=src
python -B -m quantlab.archive_catalog build
python -B -m quantlab.archive_catalog summary "$CATALOG"
python -B -m quantlab.archive_catalog select "$CATALOG" "$MATRIX" screen_geared
```

Use the catalog hash returned by build and the matrix hash shown after Check history. To change catalog storage put `--folder PATH` before the subcommand. To select from another private matrix folder add `--matrices PATH` after the policy. The commands print private JSON. Keep the catalog and outputs outside Git. A change to instrument rules requires a rebuild. The catalog ID hashes the SQLite bytes, so a different SQLite release can produce a different ID. Retain the original catalog, source pair, matrix and code for replay.

Inspect the `instruments` table read-only. Each record links to its original receipt, hash, timestamp and ordinal. The `evidence` JSON gives a value, confidence and source per field. The provider category alone yields a low-confidence candidate. Terms in names yield moderate-confidence signals. Unresolved fields stay unknown. A high-confidence rule requires an active, unique USD listing with the exact reviewed ticker, ISIN and name. The issuer URLs support product objectives, not independent historical identity validation. An objective of 1 denotes ordinary index tracking for reviewed benchmarks. The signed value describes a target, not realized exposure. No other rule assigns a numeric objective.

## Research integration

```python
from quantlab.archive_catalog import select

decision = select(studio.root / "instrument-catalogs", catalog_id,
                  studio.root / "archive-matrices", matrix_id, "screen_geared")
plan = dict(matrix=matrix_id, settings=settings, symbols=decision["symbols"])
```

Retain the complete decision and its selection hash beside the run. Pass only the three plan fields to the existing runner after fresh qualification. The CLI does not grant a studio session access to a matrix. Require enough funds for the chosen top N. For a matched batch, intersect the selected symbols across the frozen windows explicitly and retain all individual reports. Requiring survival across windows can bias the comparison.

| Policy | Selection | Saved 2021–2025 count |
|---|---|---:|
| qualified | Original qualified universe | 1,163 |
| screen_notes | Remove ETN signals | 1,152 |
| screen_geared | Also remove amplification and inverse signals | 1,027 |
| screen_specialty | Additionally remove volatility, commodity and crypto signals | 984 |
| screen_equity | Apply screen_geared and require an equity signal | 471 |
| reviewed_equity | Require affirmative issuer review of long, unit-target equity index ETFs | 98 |

Every policy starts with an authenticated matrix. Additional filters reject ambiguous or mismatched reviewed identities. Reasons cover only additional exclusions. The original matrix retains all qualification blocks. Screen policies allow unknowns and report their counts. In the 304,038-response checkpoint 373 of 471 screen_equity names had unknown leverage. The 98 reviewed matches reflect review coverage. They do not estimate the total number of ordinary equity ETFs. No name-based screen resolves past strategy changes, missing delisting proceeds or survivor bias.

## Reproduce issuer review priorities

Run `PYTHONPATH=src python -B -m quantlab.catalog_priority "$CATALOG"` with the same root and catalog folder as the archive. Use `--root PATH` and `--folder PATH` for alternate locations. Retain the JSON privately. Archived run IDs and selection frequencies are private research data.

For the December 22 second revision, 16 distinct saved runs shared the 304,038-response checkpoint. The review skipped 13 runs on a different source and counted one repeated plan only once. It reproduced the result digest of each matching receipt before ranking. Duplicate identity uses the return blob, ordered symbols and settings. An instrument receives one count per rebalance at which the strategy selects it, including repeated selections. Passive controls are excluded. Overlapping windows count separately. This measures usage in the saved research, not independent observations, dollars invested or trades executed.

| Method | Issuer-reviewed slots | Total slots |
|---|---:|---:|
| Low volatility | 8,580 | 8,640 |
| Momentum | 8,575 | 9,840 |
| Return per unit of volatility | 7,461 | 8,640 |
| Combined | 24,616 | 27,120 |

The prior release covered 768 slots. The updated catalog covers 230 of 1,163 qualified names, 228 of 530 distinct selections and all of the first 220 by frequency. The rules distinguish product structure, active management, physical backing, futures exposure, monthly resets and daily resets. Reviewed products without numeric objectives stay unknown for leverage. Only 20,836 slots have an explicitly coded objective, including ordinary index tracking coded as 1. Issuer pages and filings document the classification. The archived ticker, ISIN and exact name protect reuse of the rule. Current issuer descriptions may differ from archived names. No issuer match certifies a mandate throughout the backtest.

GCC remains in the baseline. Additional screens hold it for predecessor and successor reconciliation under the issuer's December 2020 reorganization notice. The next review queue comes from the unreviewed entries in the ranked output. When the set of saved runs changes, compare the IDs and slot counts before interpreting a coverage change.

## Adding evidence

Check the actual issuer document, directory identity and mandate before extending REVIEW. Bump VERSION, retain the source URL and update review dates. Keep a changed name or identifier out of the reviewed group until reconciled. Rerun the tests, rebuild and compare the exact same matrix before adopting any rule. A historical mandate needs a separate dated record with effective and knowledge intervals. Never backdate the current rules.
