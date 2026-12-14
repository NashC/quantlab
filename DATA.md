# QuantLab | What to buy and what to preserve

**Decision on 12 December 2026 · $0 now.** Archive the evidence you cannot recreate later. Most valuable here are the exact weekly inputs and the owner's dated decision. Buying today's history cannot recover either.

[Roadmap](ROADMAP.md) · [Risk and research choices](DESIGN.md) · [Validation and replay](PROTOCOL.md)

For current ETF research priorities and future data features, see the [historical data roadmap](DATA_ROADMAP.md). The original collection plan follows below.

## Reference data

Use the [private reference tools](REFERENCE.md) for a named diagnostic question. Keep each vintage separate and preserve the source units and rights. [Alpaca Basic](ALPACA.md) remains deferred pending archive rights. The [Mac reference checks](REFERENCE.md#scheduled-checks-and-encrypted-recovery) automate the Treasury pair at no additional cost.

## Historical ETF qualification

For the ten-fund software track, use the [provider comparison](HISTORICAL_PROVIDERS.md) and [private snapshot procedure](HISTORY.md). The schedule below describes the original study. Keep archived decisions and future research separate.

## Collection schedule

| When | Preserve privately | Purpose and limit |
|---|---|---|
| Before opening returns | Dated prior, alternative action, economic mechanism, disconfirming evidence, thresholds, opportunity cost, previous trials and AI influence | Make a change of mind observable. Link to the registered family. |
| S1 once | Two grouped Marilux exports for 2007-01-03 through 2015-12-31. Clip BIL to 2007-07-02. If full-history originals already exist, use the [owner preparation command](README.md#if-you-already-have-full-history-downloads). Save original bytes and export settings. | Development only. Reject later rows in the evaluator. Retain unadjusted and adjusted series separately. |
| S2 once after freeze and quota reset | Both symbols again, 2015-01-02 through 2025-12-31. Retain the 2015 overlap, action checks and the exact evaluation receipt. | Score 2016–25 once. Structural checks may report failure reasons without exposing the later path. |
| Every eligible weekend in S3 | Both exports covering the trailing year through the final scheduled regular session. Preserve each distinct version, session calendar, retrieval receipt, validation result, changed rows, run ID and clock. | Rebuild daily returns inside one vintage. Sufficient history for 220 sessions subject to completeness. Weekly snapshots establish what the lab had by the cutoff. They cannot establish first publication on each trading day. |
| Before each deadline | Prior holding, SPY close, moving average, target even if unchanged, decision UTC, planned fill, freeze and input hashes, or an explicit miss | This is irreplaceable prospective evidence. Never reconstruct the target from later prices. |
| Next batch | Raw proxy fill, receipt time, previous holding's earned return, costs, actual exposure, passive controls, anomalies, pending marks and corrections | Append later evidence without editing prior records. A corrected simulation belongs in a separate view. |
| On an action, discrepancy or review | Issuer event link and as-of date, split ratio, distribution and applicable ex/pay dates, source and confidence. Record observed spread context when available and permitted. | Reconcile large factor jumps. A current quoted spread cannot recover past trading costs. No automated issuer scraping. |
| Weekly and quarterly | All-in owner time, data maintenance, disputes, decisions avoided, spend, backup hashes and quarterly restore results | End collection on closure after outstanding marks settle. Retain the approved archive and negative findings. |

Weekly manual collection means one visit with two grouped downloads. Check freshness, adjustment mode and update duration. Do not run an always-on service. If automated later, keep the same deadlines, retry limits and visible missing-week behavior. A stalled process must become visible at the next run.

The private ZIP or CSV exports and their receipts are the Sprint 1 source of record. Revisit a local SQL query layer when a registered question needs recurring joins across datasets or vintages. Keep the original exports and hashes for replay.

## Weekend feed and rights

[Marilux downloads](https://marilux.dev/en/data) list full daily history up to five tickers per download, three free downloads per account per day. Use both [SPY](https://marilux.dev/en/data/SPY/) and [BIL](https://marilux.dev/en/data/BIL/) in each, once unadjusted and once adjusted for splits and dividends. Select **Daily, Regular only, US Eastern** explicitly. The ticker links default to extended hours. One spare request can retry a failed export. Wait for a reset if both must be replaced.

The catalog starts 2003-09-10 for SPY and 2007-05-30 for BIL. [Terms §3](https://marilux.dev/en/terms) allow private research, backtesting and retention of downloads and derived work after ordinary closure. Breach can require deletion. Do not redistribute raw files. The download FAQ allows personal AI analysis. Lab policy still keeps all real files out of agent sessions.

**Verify at acquisition.** Do the two grouped settings each consume one free allowance after the [three-day API trial](https://marilux.dev/en/pricing)? Does the regular-session daily close exclude extended trading on short days? Do volume units match raw shares through BIL's split? Are both windows complete? If unresolved, quarantine, preserve the reason and use fixtures. No verified historical availability archive or correction deadline. No account, entitlement, file contents or checkout was tested during planning.

## When to change feeds

1. **Keep the primary** if complete and sustainable. Consider a fallback if coverage or rights fail, data handling exceeds 15 minutes on three occasions, or two preventable misses occur within six eligible weeks. Fix the actual cause first. Calendar mistakes do not warrant a subscription.
2. **Test automation at $0.** [EODHD Free](https://eodhd.com/help/plans) covers one trailing year of daily prices, splits and dividends. A batch uses six calls across `SPY.US` and `BIL.US` using [daily prices](https://eodhd.com/financial-apis/api-for-historical-data-and-volumes) and [two action endpoints](https://eodhd.com/financial-apis/api-splits-dividends). Free history can support a new prospective series. It cannot replace the long backfill.
3. **Check comparability.** Run a separate quality check over the available common year. Reconcile dates, session definitions, distributions, unit conversions and all common weekly targets after warm-up. Investigate return differences above 1 bp and every target disagreement. If the primary is unavailable, require issuer spot checks and a standalone data qualification. No silent substitution. A new feed requires its own snapshot, freeze and prospective start. Historical comparisons using the same period remain dependent.
4. **Buy only if needed.** Request one month of EODHD EOD Historical All-World only if missing historical coverage, older corrections or a decision-changing replication requires it. State which discrepancy the money could resolve. If the answer cannot change a decision, skip it. Verify spans and local total before payment. Cancel renewal immediately if approved. Revert to the free window afterward. Never repurchase solely to keep retained data.

**Watch volume units.** [EODHD methodology](https://eodhd.com/help/methodology) specifies raw OHLC, adjusted close and volume in post-split shares. To reconstruct as-traded volume, divide reported volume by the product of all subsequent new/old share ratios through retrieval. For a 1-for-2 reverse split, 100 reported shares represent 200 earlier shares. Raw $50 × 200 gives $10,000. Truncating actions at the price end date could halve measured turnover. Isolate later split metadata inside the owner importer, use it only to restore units and never expose later prices or events to signals. Reject unverifiable units. Corrections can reach back indefinitely. [Provider terms](https://eodhd.com/financial-apis/terms-conditions) warn that prices may be indicative.

## Total incremental cost

| Choice | Cash commitment | What it buys |
|---|---|---|
| Marilux files or EODHD Free qualification | $0 upfront, $0 monthly and $0 annually within allowances | Manual backfill or limited API validation respectively. No separate exchange charge shown for the selected downloads. |
| One approved deep backfill | [USD pricing](https://eodhd.com/pricing/) lists $19.99 once for a month, then $0 with renewal canceled | Deep API access and separate actions, no guarantee of historical vintages or complete records. |
| Continuing paid access, declined | $239.88 over twelve monthly payments or $199 prepaid annually | [Plans](https://eodhd.com/help/plans) include VAT and report no extra exchange or non-display charges. Confirm local currency and total. |
| Existing Mac, software, local storage, independent encrypted backup, interactive Codex | $0 incremental assuming available capacity and allowance. Electricity unmetered. No new hardware or cloud plan. | Verify backup availability. If absent, record recovery as unproven before release. [API billing is separate](https://help.openai.com/en/articles/9039756-managing-billing-for-chatgpt-and-the-api-platform). No credits assumed or paid inference allowed. |

EODHD requires [personal eligibility](https://eodhd.com/help/personal-use). Its [storage policy](https://eodhd.com/help/storage) permits private originals, encrypted backups and derived results after downgrade. Standard monthly payments are nonrefundable. [AI and automation guidance](https://eodhd.com/help/ai-tools) permits private use within the plan. Never share access, raw data or results. Recheck terms before any use for clients or outside capital. Use only personal accounts, devices and credentials.

## Data that should wait

- **One-company forecast, only after S5C approval.** Use [SEC submissions and XBRL](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) for discovery. Save the original filing accession, period, publication evidence, first retrieval, cited passage and amendment lineage where permitted. Keep management guidance and owner forecasts as separate dated records. A current aggregate cannot reconstruct a prior forecast. [EDGAR access guidance](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data) specifies a declared user agent, a 10 requests/second ceiling and possible subsequent corrections. Prefer manual retrieval for a single company.
- **Cross-sectional equities.** Only reconsider a licensed history with dead securities, identifier changes, delisting proceeds, dated membership and as-published fundamentals once a registered question requires it. Require a sample demonstrating those fields, private retention rights and a separate budget first.
- **Do not collect by default.** Options, ticks, order books, full news archives, broad filings, analyst estimates or macro releases. A forecast against consensus would need legally retainable contemporaneous forecasts before the first comparison. Start only when a named question warrants the series.
