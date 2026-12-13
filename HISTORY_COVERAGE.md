# Historical ETF coverage

The audit asks how many US regular sessions have one daily bar per fund, from the earliest targeted close through a supplied date. Run it separately for each provider and snapshot. Merging snapshots before counting can hide missing rows and revisions.

## First close targets

The reference cutoff below is **December 11, 2026**. Counts are XNYS expectations under `exchange_calendars` 4.13.4 and do not describe downloaded data. These targets use documented trading or closing-price history where available. Fund launch can precede the first trade. Where evidence establishes only the start of a price series, obtain exchange confirmation before calling an earlier session untradeable.

| Symbol | Start | Sessions | Basis |
|---|---|---:|---|
| SPY | 1993-01-29 | 8,526 | [First AMEX trade in a filing](https://www.sec.gov/Archives/edgar/data/1222333/000119312513023294/d473476dfwp.htm) follows [State Street’s January 22 inception](https://www.ssga.com/us/en/individual/etfs/state-street-spdr-sp-500-etf-trust-spy). |
| QQQ | 1999-03-10 | 6,984 | [Invesco inception](https://www.invesco.com/us/en/financial-products/etfs/invesco-qqq-trust-series-1.html) and [launch-day coverage](https://www.cbsnews.com/news/nasdaq-100-stock-starts-trading/). Check ticker continuity across the fund’s full history. |
| IWM | 2000-05-26 | 6,676 | [Citi’s ETF history, Annex A](https://www.citibank.com/icg/docs/GEONAVI8_Index_Supplement.pdf#page=86) and [price catalog](https://eoddata.com/stockquote/AMEX/IWM.htm) start four days after [fund launch](https://www.ishares.com/us/literature/fact-sheet/iwm-ishares-russell-2000-etf-fund-fact-sheet-en-us.pdf). |
| EFA | 2001-08-17 | 6,367 | [MSCI’s AMEX launch announcement](https://www.msci.com/downloads/documents/press-releases/media-room/20010817_pr.pdf) and [closing-price history in a filing](https://www.sec.gov/Archives/edgar/data/72971/000119312511000353/d424b2.htm) follow [August 14 launch](https://www.ishares.com/us/literature/fact-sheet/efa-ishares-msci-eafe-etf-fund-fact-sheet-en-us.pdf). |
| IEF | 2002-07-26 | 6,135 | [AMEX debut](https://www.plansponsor.com/bond-etfs-debut/) after [July 22 launch](https://www.ishares.com/us/literature/fact-sheet/ief-ishares-7-10-year-treasury-bond-etf-fund-fact-sheet-en-us.pdf). |
| TLT | 2002-07-26 | 6,135 | [AMEX debut](https://www.plansponsor.com/bond-etfs-debut/) after [July 22 launch](https://www.ishares.com/us/literature/fact-sheet/tlt-ishares-20-year-treasury-bond-etf-fund-fact-sheet-en-us.pdf). |
| EEM | 2003-04-11 | 5,956 | [Daily closing history in a filing](https://www.sec.gov/Archives/edgar/data/1318281/000119312508091327/dfwp.htm) and [price catalog](https://www.eoddata.com/stockquote/AMEX/EEM.htm) follow [April 7 launch](https://www.ishares.com/us/literature/fact-sheet/eem-ishares-msci-emerging-markets-etf-fund-fact-sheet-en-us.pdf). |
| VNQ | 2004-09-29 | 5,587 | [Citi’s ETF history, Annex A](https://www.citibank.com/icg/docs/GEONAVI8_Index_Supplement.pdf#page=86) and [price catalog](https://www.eoddata.com/stockquote/AMEX/VNQ.htm) follow [Vanguard’s September 23 inception](https://institutional.vanguard.com/assets/corp/fund_communications/pdf_publish/us-products/fact-sheet/F0986.pdf). |
| GLD | 2004-11-18 | 5,551 | [State Street listing date](https://www.ssga.com/us/en/institutional/etfs/spdr-gold-shares-gld) and [price catalog](https://eoddata.com/stockquote/AMEX/GLD.htm). |
| BIL | 2007-05-30 | 4,917 | [AMEX’s trading launch announcement](https://br.advfn.com/noticias/PRNUS/2007/artigo/20838452) and [daily history](https://www.eoddata.com/stockquote/AMEX/BIL.htm) agree on May 30, after [State Street’s May 25 listing](https://www.ssga.com/us/en/individual/etfs/state-street-spdr-bloomberg-1-3-month-t-bill-etf-bil). Verify any earlier bar as a trade before admitting it. |

BIL limits the potential ten-fund panel to 4,917 closing observations or 4,916 close-to-close returns through the reference cutoff. Confirm the actual overlap before comparing portfolios. Do not splice a proxy or fill a hole with a previous close.

**QQQ continuity.** The shares traded as QQQQ from [December 1, 2004](https://www.nasdaqtrader.com/Content/NewsAlerts/ISEMics/MIC-2004-26%24Nasdaq_100_Index_Shares_%28QQQ%29_Trading_hours%2420041201.pdf) until the [March 23, 2011 return to QQQ](https://nasdaqtrader.com/TraderNews.aspx?id=ETA2011-21). Confirm that the provider follows the same trust across both transitions. The coverage check uses the current symbol. It cannot authenticate a vendor’s mapping or join aliases.

## Ten-fund overlap

`panel_coverage(dates_by_symbol, through=cutoff)` uses the latest first-close target and the same XNYS schedule as each fund. Missing funds block the whole panel. A duplicate makes that fund’s close ambiguous for the session. The per-fund check below still identifies duplicates separately.

- `common_sessions` counts sessions with exactly one bar for each ETF. `common_returns` counts pairs of adjacent eligible XNYS sessions. A single internal gap breaks two return intervals. A weekend or exchange closure leaves the adjoining sessions consecutive.
- `gaps` gives the union of missing or ambiguous sessions. `gaps_by_symbol` attributes them to funds. These ranges can overlap. `longest_run` identifies the earliest longest uninterrupted stretch, or is null for no overlap.
- A panel **PASS** establishes only common-window date coverage. Earlier individual histories may still be incomplete. Review actions, instrument identity and price quality independently before using any return.

[Calendar regression tests](tests/test_history_coverage.py) include short sessions and unscheduled closures around the [September 2001 reopening](https://www.sec.gov/investor/mktrecovery.shtml), [Hurricane Sandy](https://www.sec.gov/files/rules/sro/nyse/2013/34-70099.pdf#page=5) and [January 9, 2025](https://ir.theice.com/press/news-details/2024/The-New-York-Stock-Exchange-Will-Close-Markets-on-January-9-to-Honor-the-Passing-of-Former-President-Jimmy-Carter-on-National-Day-of-Mourning/default.aspx).

## Reading a report

`quantlab.history_coverage.coverage(symbol, dates, through=cutoff)` accepts the unsuffixed ticker, an iterable of US session dates and a `datetime.date` cutoff inclusive of that date. Supply a cutoff after the latest expected close has settled. XNYS is the lab’s common US equity calendar, including short sessions. It cannot establish a security-specific halt, venue exception or absence of trades. Check anomalies against exchange records.

- **PASS** requires every expected session exactly once and no other dates. Order is irrelevant for this check. Price quality, action completeness, point-in-time availability, rights and permission to use a dataset require separate checks.
- **REVIEW** reports consecutive missing sessions as `leading`, `internal`, `trailing` or `entire` gaps. A trailing gap measures stale coverage relative to the cutoff. Even a provider with a deliberately shorter window will show a leading gap.
- `observed_first`, `observed_last` and `observed_sessions` refer to unique matched sessions. `unexpected` counts all rows per date outside the calendar or window, including earlier and later rows. `duplicates` gives the full multiplicity of repeated dates. `duplicate_rows` counts copies beyond the first and can overlap `unexpected_rows`. Do not add these counts.

## Audit a snapshot alongside a partial delivery

Run both checks with the same [issuer evidence](HISTORY_EVENTS.md) and preserve the two JSON outputs in a new private directory outside Git. The following example assumes the archive and inventory have already been [verified](HISTORY.md). A staged delivery can also be checked before any snapshot exists.

```sh
(
set -eu
umask 077
export QL_HOME="${QL_HOME:-$HOME/.quantlab}"
audit=$(mktemp -d "$QL_HOME/history/audit-XXXXXXXX")
uv run --locked --offline python -m quantlab history verify "$INVENTORY_SHA256" \
  --staged --events "$EVENTS_DIR" > "$audit/staged.json"
result=0
uv run --locked --offline python -m quantlab history qualify "$SNAPSHOT_SHA256" \
  --inventory "$INVENTORY_SHA256" --events "$EVENTS_DIR" > "$audit/qualification.json" || result=$?
printf 'Qualification exit %s. Reports in %s\n' "$result" "$audit"
exit "$result"
)
```

Require a complete [qualification report](HISTORY_QUALIFICATION.md). Exit 2 with a valid `BLOCKED` report is an actionable finding. An absent or malformed report is a failed audit. Keep all nonzero exits blocked. Check that `inventory` in the qualification report equals the standalone staged JSON and that the evidence hashes, start and cutoff agree before comparing counts.

| Question | Fields to inspect |
|---|---|
| Which dates block common returns? | Use `panel.gaps_by_symbol` and `panel.common_returns` from the snapshot. Never fill a gap using a staged bar. |
| Which early dates are missing? | Check `current_assessment.funds[ETF].coverage.gaps` against the fund's own target. Report gaps preceding the common window separately. |
| Which files still need collecting? | In the staged report inspect `funds[ETF].raw` and `.adj` separately. A null entry means the file is missing. Inspect `window_usable`, `window_invalid` and `window_missing` for each supplied file. |
| What else blocks qualification? | Check `funds[ETF].blockers`, `funds[ETF].volume.sessions_checked` and `independent_events.funds[ETF].issues` in the qualification report. Zero flags with zero sessions checked provides no evidence of agreement. |

The staged JSON also reports `funds[ETF].window_pairs`. Its `sessions` count requires a usable raw bar and a usable adjusted bar **on the same session**. `first_unpaired` locates the earliest missing or invalid pair. `adjacent_returns` counts consecutive XNYS pairs of such sessions. A missing file leaves both counts at zero. These diagnostics cannot certify adjustment conventions, retrieval timing or volume units.

Prioritize missing pairs and in-window discrepancies before pre-window backfills. Preserve raw, adjusted and issuer files exactly as received. For the intended ten-fund window, obtain a consistent capture with confirmed retrieval times. The [offline dashboard](HISTORY_DASHBOARD.md) can present the two deliveries side by side.
