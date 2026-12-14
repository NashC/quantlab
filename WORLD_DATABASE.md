# Worldwide history in DuckDB

The [Historian](HISTORIAN.md) remains the source of record. This private analysis database is a rebuildable projection of one SQLite vintage. It groups prices, distributions and splits by the exact provider market and code and [screens each address](WORLD_SCREEN.md) as responses arrive. No credential, Pi connection or provider request is involved.

The [scheduled Mac worker](WORLD_MAINTENANCE.md) checks new receipts hourly. Close independent writers before manual refresh. The standalone verification command always recomputes all loaded rows.

## Refresh and verify

Run from the checkout using the locked research environment. DuckDB 1.5.6 matches the market tools. The original HistoryTools environment may lack DuckDB. Keep the downloader and its environment unchanged.

```sh
umask 077
uv run --offline --locked python -B -m quantlab.world_database 2026-12-13
uv run --offline --locked python -B -m quantlab.world_database 2026-12-13 --verify
```

The default output is `~/Library/Application Support/QuantLab/Market/Historian/world-2026-12-13-v2.duckdb`. Version 2 builds a separate cache and leaves the original unsuffixed file untouched. Keep it outside Git and the backed-up source archive. To rebuild, give both commands a new private `--out` path ending in `.duckdb`. The earlier [ETF warehouse](P13_WAREHOUSE.md) has separate captures and a study pin workflow. Do not substitute a worldwide database for a study pin.

* A refresh fixes the last saved SQLite response at startup and releases the read lock between short pages. Later receipts wait for the next refresh. `--limit 300` processes at most 300 new responses. Repeating the command resumes from the last committed batch. Each batch updates tables, findings and the checkpoint together. One incomplete address can span two batches. The report records the source counts at both start and finish. A successful verification covers the loaded prefix. Check `caught_up` and `pending_at_finish` to see whether later responses still need importing.
* `--follow` runs the first refresh and checks for new receipts every five minutes until stopped with Control-C. It closes both databases between refreshes. This foreground mode needs no scheduling and cannot start another downloader. Close independent DuckDB readers before writing. On a lock conflict or error, investigate and repeat the command.
* Before adding data, the refresh checks stored row counts and the sum of DuckDB row hashes for each table. These checks detect accidental edits such as changing a price or deleting a warning. They depend on the locked DuckDB version and do not authenticate the database. A mismatch stops the refresh before any new rows are added. Investigate with `--verify`. If necessary rebuild from the verified archive to a fresh path.
* Every batch reconciles rows against receipts before it commits. Only new rows need new checksums for append-only tables. Findings can change as new endpoints arrive and are checked in full.
* Each refresh hashes the complete previously loaded SQLite prefix, including compressed bytes, times and intake fields. Its SHA-256 matches the [archive audit](HISTORIAN.md#check-the-worldwide-archive) for the same response count. It verifies the original digest, times, structure and recorded intake findings for new responses. Directories come from the saved responses. An unlisted history, changed prefix, truncation or version mismatch stops the import. Reconcile source changes before rebuilding.
* `--verify` opens both databases read-only, replays every loaded response, compares typed rows including multiplicity in both directions and reproduces all findings. Both modes check the stored table and view definitions. Full replay detects changes a row count alone would miss. It leaves newer receipts pending. Run this before relying on a cache for analysis. A normal refresh checks row accounting and reports `verified=false` because it skips this full replay. The [backup and quota audit](HISTORIAN.md#check-the-worldwide-archive) remains separate.
* The importer checks free space before and during writes, reserving the 50 GiB floor, the current research restore, growth of the source file and 3 GiB of working room. Temporary space is capped at 512 MB in DuckDB. Future downloads and the derived database compete for the same disk. Monitor [capacity](HISTORIAN_FORECAST.md) as the mix changes. A low-space stop preserves previously committed work.

## Query the private database

```sh
uv run --offline --locked python -B - <<'PY'
from pathlib import Path
import duckdb
folder = Path.home() / "Library/Application Support/QuantLab/Market/Historian"
with duckdb.connect(str(folder / "world-2026-12-13-v2.duckdb"), read_only=True) as db:
    print(db.execute("SELECT * FROM checkpoint").fetchone())
    print(db.execute("SELECT screen_status, count(*) FROM coverage GROUP BY 1 ORDER BY 1").fetchall())
    print(db.execute("""SELECT session, close_price, adjusted_close, volume, screen_status
                        FROM world_prices WHERE market=? AND code=?
                        ORDER BY session DESC, ordinal DESC LIMIT 5""", ["US", "AAA"]).fetchall())
PY
```

| Relation | Grain and use |
|---|---|
| `checkpoint` | Vintage, schema, screening version, loaded count, source digest and table checks. Record these with analysis outputs. |
| `receipts` | One saved response including the exchange list, directories and empty histories. `id` is the SQLite row ID within this vintage. `job` and `sha256` identify the original. |
| `listings` | Every directory entry including unsupported codes and active or delisted collisions. `addressable` uses the current ampersand-aware grammar. A listing alone carries no point-in-time membership guarantee. |
| `coverage` | One row per started market and code. Endpoint counts distinguish pending (NULL) from received empty (0). Intake flags and address screens are separate. |
| `world_prices`, `world_distributions`, `world_splits` | Normalized observations with source hash, receipt time, address, screen status and zero-based source ordinal. Duplicate dates remain separate. Raw and vendor-adjusted fields remain distinct. |
| `rejects` | Receipt and ordinal of rows with missing or unrepresentable fields. A rejected row blocks the address and the original remains in SQLite. |
| `quality_queue` | Grouped findings including severity, endpoint, count and examples. [Review rules and queries](WORLD_SCREEN.md). |

Prices, volume and amounts use exact `DECIMAL(38,16)` storage. Split terms and optional distribution metadata retain provider text. The base tables `prices`, `distributions` and `splits` join to `receipts` on `id`. Joining raw listings or multiple same-day actions directly to prices can multiply rows. Do not fill gaps or infer tradability, settlement, independent actions or total returns from a screen result. Every address has `research_authorized=false`. Use the [study-specific acceptance check](STUDY_ACCEPTANCE.md) for the ETF study.

## Version 2 replay

The December 13 replay through 8:28:46 p.m. Eastern matched all 7,704 saved responses to the same archive digest used by the successful restore and quota audit. The cache contained 332,084 directory entries, 2,988,634 price rows, 48,701 distributions and 364 splits. No rows failed normalization. The screen recorded 1,691 cleared addresses, 795 reviews and 35 blocks across 2,521 completed US histories. One price response was empty and 34 histories had invalid closes or volume. No address received research approval.

The original 4,914-response sample had the same source digest in both versions. Version 2 moved 20 addresses from screened to review, leaving 1,096 screened, 473 under review and 22 blocked on that exact sample. The additional 2,790 responses were then imported incrementally. The replay verified all stored fields and findings against the originals.

## Original version 1 sample

The December 13 refresh through 8:02:55 p.m. Eastern covered 4,914 saved responses. The initial build processed 4,374 and the next refresh added 540. A full read-only replay matched 332,084 directory entries, 1,581,136 prices, 29,305 distributions, 214 splits and 1,617 grouped findings. No rows failed normalization.

Of 1,591 complete US addresses, 1,116 cleared the structural screen, 453 needed review and 22 were blocked. One had no price rows and 21 had invalid closes or volume. The sample starts with US ETF histories in queue order. These counts do not estimate global data quality.

BIL was the sole overlap with the earlier selected ETF histories. Both directions of an `EXCEPT ALL` comparison matched all 4,917 dated OHLC, adjusted close and volume observations, 129 distributions (date, currency, both amounts, declaration, record and payment dates) and one dated split ratio. This checks consistency between two EODHD deliveries. Independent evidence is still required for the [Treasury study](P13_STUDY.md).
