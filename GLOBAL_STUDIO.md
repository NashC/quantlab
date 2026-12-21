# Global ETF coverage

Use the local research interpreter against the existing Historian projection and its matching private quality snapshot.

```sh
.venv/bin/python -IB -m quantlab.studio_global --year 2025
.venv/bin/python -IB -m quantlab.studio_global --year 2025 --market TO --details
```

The command prints JSON to standard output. Treat output as private. It does not make provider calls or update the warehouse. Override the paths together with `--database`, `--snapshot` and `--source` for another copy of the same supported vintage. A mismatch between the exchange receipt, projection, table checks or quality evidence stops processing.

Each address counts once by market and ticker, including those without downloaded history. Group counts identify the listing market's country from the exchange directory, venue and quote currency. An unresolved country remains unknown. ETF rows that cannot be addressed are counted separately. Complete responses include successfully retained empty action histories. Reason counts overlap and measure affected addresses. Use `--details` to inspect session counts per address. A missing session count of null means the calendar was unavailable. Counts span the entire requested year, including dates outside a fund's lifetime.

Only USD US listings on supported venues can be structural candidates. Confirm exact listing identity, corporate actions, calendar, currency, panel and warm-up before running a study. Foreign venue calendars for matching active pilot instruments are provisional diagnostics. FX, foreign corporate actions and listing histories remain unqualified. No result from this inventory authorizes research or trading.
