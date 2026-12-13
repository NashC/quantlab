# Macro indicators as known on a past date

P5.3 reconstructs the inflation, unemployment and short-term credit information in an ALFRED vintage. All commands run offline. The demo uses invented data and leaves the archive alone.

```sh
uv run --locked --offline python -m quantlab.macro demo
```

In the demo the CPI level stays at 103 while a revision changes the year-earlier level from 100 to 101. The reported year-over-year change falls from 3% to about 1.98%. The prior decision still sees the old denominator.

## Import original periods

For each series, use the St. Louis Fed's [ALFRED download form](https://alfred.stlouisfed.org/help/downloaddata) with **Observations by Real-Time Period**, **Zipped Tab Delimited Text**, original units and native frequency. Include every available revision date and explicitly select the desired final vintage date. Keep the ZIP, README, selection details, attribution and retrieval evidence privately. Use only sources authorized for local storage and backup. Pass the unmodified data file from each ZIP to the importer.

| ALFRED series | Quantity | Output |
| --- | --- | --- |
| [CPIAUCSL](https://alfred.stlouisfed.org/series?seid=CPIAUCSL) | BLS monthly seasonally adjusted consumer price index | Percentage change from the exact same month one year earlier in the selected vintage |
| [UNRATE](https://alfred.stlouisfed.org/series?seid=UNRATE) | BLS monthly seasonally adjusted unemployment rate | Percent of the labor force |
| [RIFSPPNA2P2D90NB](https://alfred.stlouisfed.org/series?seid=RIFSPPNA2P2D90NB) and [RIFSPPNAAD90NB](https://alfred.stlouisfed.org/series?seid=RIFSPPNAAD90NB) | Federal Reserve Board daily nonfinancial commercial paper rates with 90-day maturities | A2/P2 minus AA on the same observation date, multiplied by 100 for basis points |

The spread measures short-term nonfinancial funding conditions. The [Board's methodology](https://www.federalreserve.gov/releases/cp/about.htm) describes estimates from transactions and the usual publication lag. ALFRED lists release histories for both legs starting in February 2014. Earlier observation dates in a later release cannot establish what an earlier investor knew. Each leg can be inspected independently with `--history`. Both snapshots are required for a spread.

In this example the final requested vintage is December 11, 2026. Replace the directory and date with your actual files and selected vintage. The importer checks the header, date bounds and overlaps. It cannot authenticate a local file, verify the declared final vintage or detect every omitted vintage. Keep the two-column FRED current-history CSV separate because it lacks the revision dates.

```sh
umask 077
export QL_HOME="$HOME/.quantlab"
files="$HOME/Downloads/alfred"
for series in CPIAUCSL UNRATE RIFSPPNA2P2D90NB RIFSPPNAAD90NB
do
    uv run --locked --offline python -m quantlab.macro import "$series" "$files/$series.txt" --through 2026-12-11
done
```

Each import prints a full snapshot ID. The receipt in `$QL_HOME/history/macro` binds the series, local import time, declared vintage horizon and hashes of the original and normalized files under `history/objects`. Reimporting a later file creates a separate receipt. Keep these private. The installed reference monitor does not fetch or replay this collection automatically.

## Reconstruct and compare

Replace the ID placeholders below with the 64-character hashes printed for each series. One to four distinct series are accepted. Each query verifies the hashes and rebuilds the normalized rows before reading them.

```sh
uv run --locked --offline python -m quantlab.macro verify CPI_ID
uv run --locked --offline python -m quantlab.macro as-of CPI_ID UNRATE_ID A2_ID AA_ID \
    --at 2026-12-11T16:00:00-05:00 --since 2026-12-01T16:00:00-05:00 --history
```

- `--at` requires an offset-aware decision time. The query uses the previous calendar day in Chicago, respecting daylight saving. For the example, December 10 is the selected vintage. This deliberately excludes the current day's releases. An observation is valid from its real-time start through its inclusive real-time end. An open end cannot extend a query beyond the declared horizon.
- The default reconstructs historical vintages from later files. [ALFRED explains](https://alfred.stlouisfed.org/help) how release dates may be inferred and when updates arrive. Intraday availability and actual local receipt at the time remain unproven. Add `--local-only` to require every selected receipt to predate or equal each decision timestamp, including the earlier timestamp when comparing.
- `--history` includes each visible observation and its real-time start, with unavailable values marked missing or expired. Future revisions and expiry dates stay hidden. A missing credit leg or CPI denominator produces a null. The summary reports the last visible date even if its value is unavailable. Check the dates for staleness. A date absent from both credit legs is outside the reported union.
- `--since` reports differences between the two selected vintages, including additions, revised values, unavailable observations and restored values. Intermediate changes that cancel out are invisible in this comparison. Use the verified source periods to audit those changes.
- Values are decimal strings or JSON null. The lab performs no interpolation. Coverage gaps, changes in historical series definitions and vintage selection still require review. None of these outputs qualify ETF history or enter a registered backtest.

The Python entry point is `quantlab.macro.as_of(home, keys, at, history=True, since=earlier)`. Tests use synthetic tab-delimited files and temporary archives. No live ALFRED data were imported during development.

## Trace changes in derived indicators

`--since` now includes `changes.indicators` alongside the source-level changes. Both dates recompute the indicators from the vintages visible then. A revision of the prior year's index can move inflation even if this year's index stays fixed. The change is in percentage points for CPI growth and unemployment, or basis points for the commercial paper spread. Missing inputs leave the change null. A missing leg that becomes available is marked restored.

For each indicator the summary reports the latest visible row even when its value is null. `last_available_date` and `observation_age_days` describe the last nonmissing observation, measured from its period label to the selected vintage date. Monthly labels use the first of the month. This is distinct from elapsed time since publication. Old values are never substituted into a missing latest row.
