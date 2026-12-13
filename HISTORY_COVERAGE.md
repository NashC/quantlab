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

## Sector and industry archive

The expected counts through December 11, 2026 total 68,268 sector and 80,844 industry closes. The sector targets use State Street’s listing dates. For the 2005 and 2006 industries, the [funds’ annual report filed with the SEC](https://www.sec.gov/Archives/edgar/data/1064642/000095013506005497/b61657a1nvcsr.txt) identifies the commencement of trading in each fund’s financial highlights. The 2011 industry listing dates agree with the [January NYSE Arca filing](https://www.sec.gov/Archives/edgar/vprr/1103/11030761.pdf#page=2) and [September launch coverage](https://www.plansponsor.com/ssga-launches-three-new-etfs/).

Seven historical trading dates differ from the current fund pages. The November 2005 KBW funds began trading on November 15, five sessions after their November 8 listing dates. KRE began trading June 22, 2006, three sessions after its June 19 listing date. XME, XOP and XRT began trading June 22, one session earlier than the June 23 dates on their fund pages. The [KBE](https://www.eoddata.com/stockquote/AMEX/KBE.htm), [KRE](https://www.eoddata.com/stockquote/AMEX/KRE.htm) and [XOP](https://www.eoddata.com/stockquote/AMEX/XOP.htm) price catalogs also start on the annual report’s dates. A missing first bar needs review against trading records before changing a target.

| Group | First target | Sessions per ETF | State Street fund pages |
|---|---|---:|---|
| Sector | 1998-12-22 | 7,036 | [XLB](https://www.ssga.com/us/en/intermediary/etfs/state-street-materials-select-sector-spdr-etf-xlb), [XLE](https://www.ssga.com/us/en/intermediary/etfs/state-street-energy-select-sector-spdr-etf-xle), [XLF](https://www.ssga.com/us/en/institutional/etfs/state-street-financial-select-sector-spdr-etf-xlf), [XLI](https://www.ssga.com/mainfund/xli), [XLK](https://www.ssga.com/mainfund/XLK), [XLP](https://www.ssga.com/us/en/intermediary/etfs/state-street-consumer-staples-select-sector-spdr-etf-xlp), [XLU](https://www.ssga.com/us/en/individual/etfs/state-street-utilities-select-sector-spdr-etf-xlu), [XLV](https://www.ssga.com/us/en/intermediary/etfs/state-street-health-care-select-sector-spdr-etf-xlv), [XLY](https://www.ssga.com/us/en/intermediary/etfs/state-street-consumer-discretionary-select-sector-spdr-etf-xly) |
| Sector | 2015-10-08 | 2,811 | [XLRE](https://www.ssga.com/us/en/institutional/etfs/state-street-real-estate-select-sector-spdr-etf-xlre) |
| Sector | 2018-06-19 | 2,133 | [XLC](https://www.ssga.com/us/en/intermediary/etfs/state-street-communication-services-select-sector-spdr-etf-xlc) |
| Industry | 2005-11-15 | 5,301 | [KBE](https://www.ssga.com/us/en/intermediary/etfs/state-street-spdr-sp-bank-etf-kbe), [KIE](https://www.ssga.com/us/en/intermediary/etfs/state-street-spdr-sp-insurance-etf-kie), [KCE](https://www.ssga.com/us/en/intermediary/etfs/state-street-spdr-sp-capital-markets-etf-kce) |
| Industry | 2006-02-06 | 5,246 | [XBI](https://www.ssga.com/us/en/individual/etfs/state-street-spdr-sp-biotech-etf-xbi), [XHB](https://www.ssga.com/us/en/individual/etfs/state-street-spdr-sp-homebuilders-etf-xhb), [XSD](https://www.ssga.com/us/en/individual/etfs/state-street-spdr-sp-semiconductor-etf-xsd) |
| Industry | 2006-06-22 | 5,151 | [KRE](https://www.ssga.com/us/en/institutional/etfs/state-street-spdr-sp-regional-banking-etf-kre), [XPH](https://www.ssga.com/us/en/institutional/etfs/state-street-spdr-sp-pharmaceuticals-etf-xph), [XME](https://www.ssga.com/us/en/individual/etfs/state-street-spdr-sp-metals-mining-etf-xme), [XOP](https://www.ssga.com/us/en/individual/etfs/state-street-spdr-sp-oil-gas-exploration-production-etf-xop), [XRT](https://www.ssga.com/us/en/individual/etfs/state-street-spdr-sp-retail-etf-xrt) |
| Industry | 2011-01-27 | 3,993 | [XTN](https://www.ssga.com/us/en/intermediary/etfs/state-street-spdr-sp-transportation-etf-xtn), [XHE](https://www.ssga.com/us/en/institutional/etfs/state-street-spdr-sp-health-care-equipment-etf-xhe), [XTL](https://www.ssga.com/us/en/institutional/etfs/state-street-spdr-sp-telecom-etf-xtl) |
| Industry | 2011-09-29 | 3,823 | [XAR](https://www.ssga.com/us/en/individual/etfs/state-street-spdr-sp-aerospace-defense-etf-xar), [XHS](https://www.ssga.com/us/en/individual/etfs/state-street-spdr-sp-health-care-services-etf-xhs), [XSW](https://www.ssga.com/us/en/institutional/etfs/state-street-spdr-sp-software-services-etf-xsw) |

The [EODHD downloader](EODHD_HISTORY.md) keeps these funds in separate receipts. Schema 3 snapshots measure coverage for each included fund and overlap from the latest first-close target in the receipt. Use `history verify`, `history diagnose` and `history compare` for these snapshots. They cannot enter the study qualification or release process. The daily rotation and previous ten-fund snapshots retain their original universe.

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
