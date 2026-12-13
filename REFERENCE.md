# Private reference data

These commands answer four separate questions about interest rates, volatility, changes in fund size and common factor exposures. Each can run on demand. The scheduled checks below also support automatic Treasury collection. All are isolated from the historical ETF qualification gate, live Pi collection, portfolio dashboard and archived strategy. There is no subscription or key setup.

Use the locked research environment. In the examples, replace FILE and SNAPSHOT with an authorized private source and the exact 64-character ID printed by the import.

```sh
export QL_HOME="$HOME/.quantlab"
uv run --locked --offline python -m quantlab reference --help
uv run --locked --offline python -m quantlab reference treasury curve 2026
uv run --locked --offline python -m quantlab reference verify SNAPSHOT
```

The uv offline flag controls dependency resolution. **Treasury without a file makes one HTTPS request.** All other paths use local files. Run the remaining examples with the same environment.

| Question | Entry point and units |
|---|---|
| How did rates and the yield curve change? | [Treasury](TREASURY.md) annual XML, nominal par and bill rates in annual percentage points. |
| Which dates have usable implied volatility levels? | [Volatility](#inspect-a-volatility-file) CSV, index points, in memory. |
| How much change in fund size came from net issuance? | [Issuer workbooks](FUND_FLOWS.md) for EEM, EFA, IEF, IWM and TLT. USD estimates and explicit exclusions. |
| What exposures explain a set of historical daily returns? | [Fama–French](FACTORS.md) daily US three- and five-factor files. Decimal returns and descriptive regressions. |

The [Alpaca review](ALPACA.md) explains why there is no additional equities connector.

## Inspect a volatility file

```sh
python -m quantlab reference volatility VIX FILE
python -m quantlab reference volatility VVIX FILE
```

[Cboe lists daily VIX and related histories](https://www.cboe.com/tradable-products/vix/vix-historical-data). Its [website terms](https://www.cboe.com/terms/) limit downloading and restrict copying, storage, verification of other data and derivative use. Only use a file you have rights to process. Keep notices intact. No automated download, stored copy, comparison against another dataset or integration into backups is included here. The command requires no archive. It reports close-only counts and compares date labels between the first and last observation with the ETF trading calendar. `xnys_missing`, `xnys_extra` and `first_missing` highlight alignment issues for review. The ETF calendar alone cannot establish a Cboe publishing error. Testing used invented data.

The Python function `quantlab.volatility.parse(index, data)` reads UTF-8 CSV bytes. Headers are `DATE,OPEN,HIGH,LOW,CLOSE`, `DATE,CLOSE` or `DATE,<index>`. The CLI checks standard filenames such as `VIX_History.csv` and rejects conflicting labels. Supply the correct symbol for generic headers. The symbol cannot be inferred from OHLC. Dates may be ISO or US month/day/year. Observations are sorted. Empty or all-zero open/high/low triples leave those three fields null. Other incomplete bars, nonpositive closes, impossible ranges, weekend dates, duplicate dates and mismatched named columns fail. No interpolation or completeness claim. An index level is neither a realized return nor a tradable volatility position. Keep VXO and VIX futures separate.

## Read a verified snapshot

For Treasury, fund flows and factors, a successful import writes source bytes and normalized JSON under `$QL_HOME/history/objects` and a separate manifest under `history/references`. Files are addressed by SHA-256. The manifest records the parser schema, source mode, series, observation time, date range, counts, units and hashes. Keep provider receipts and notices with the original private source. A local import records an upper bound on retrieval. It cannot prove earlier publication, authenticity or a complete vintage.

```python
import os
from pathlib import Path
from quantlab.reference import replay

manifest, rows = replay(Path(os.environ["QL_HOME"]), "SNAPSHOT")
```

New schema 2 receipts include Treasury quote counts and exclusions or factor model and vintage when applicable. Only direct Treasury collection records HTTPS provenance. Previously saved schema 1 receipts remain separate. Replay checks both hashes and rebuilds the normalized rows and manifest from the original bytes. Use the matching checkout and locked environment after code changes. Never combine revised snapshots by silently overwriting earlier dates. An exposure fit verifies its factor snapshot first and prints the return file hash. Keep the input returns and output privately if a fit needs to be repeated.

## Scheduled checks and encrypted recovery

The [Mac backup job](collector/backup/README.md#reference-data-upgrade) runs an optional installed copy of these tools. Only the two [Treasury XML feeds](https://home.treasury.gov/treasury-daily-interest-rate-xml-feed) are requested automatically. The target is the latest weekday at 18:00 New York time, normally reached by the 18:35 run. January 1 and its Monday observance use the preceding weekday. A delayed wake retrieves the latest applicable annual file. It cannot reconstruct a missed vintage. This requires a logged-in Mac. The Pi continues to run EODHD independently.

- A direct capture since the cutoff with current quotes suppresses further requests for that series. Local XML does not count. For an earlier quote date, allow one additional successful capture from 20:00 New York time (normally 20:35). A first capture after 20:00 also satisfies this retry window. Failed requests retry on the next hourly run. The status distinguishes the quote date, collection target and retrieval time.
- [Issuer workbooks](FUND_FLOWS.md) and [factor ZIPs](FACTORS.md) enter through the local import commands. Retain original notices. Only import files permitted for private storage and backup. Monitor their latest local snapshots without automatic issuer or factor requests. Cboe and Alpaca remain outside this pipeline. Keep restricted files outside the backed-up directory.
- Each new or forced research restore hashes every reference manifest, original and normalized object. The installed parser rebuilds the latest two snapshots per series by retrieval time from the restored tree. For Treasury it first selects the newest requested year, keeping local XML separate from direct captures. A backfill of an older year cannot displace the current feed. The report links the previous receipt and dates the first change, removal or historical insertion. New days appended after the previous end date are expected. A new release or failed replay forces another restore. An unchanged verified snapshot reuses its checksummed report.
- [Data health](market/README.md#open-the-pages) shows counts, receipt prefixes, observations and checks. **Verified** means the latest stored evidence passed its checks. A local import has no freshness guarantee. **Review** includes quotes one to four calendar days behind target, changes to overlapping rows, removed or inserted historical dates, mismatched Treasury dates, missing tenors previously present, long Treasury gaps, withheld flow intervals, missing factor vintages and missing XNYS dates in the common window. These are prompts for investigation. **Attention** includes missing direct feeds, failed requests, unsuccessful replay and Treasury observations more than four calendar days behind the target. This tolerance allows for closures, without certifying the publication calendar.

A successful backup can contain an unsuccessful data check. Inspect both results before using a snapshot. This integration never passes reference levels into portfolio or strategy calculations.
