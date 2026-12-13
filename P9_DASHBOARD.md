# Historical data audit

Open a single offline page to compare all ten ETFs across separately captured EODHD deliveries. Generate the summary with [the historical audit](src/quantlab/historical_audit.py). A blocked audit exits with code 2 and still emits a reviewable JSON report. Use the report from that run, including its original pilot and capture records.

```sh
uv run --locked --offline python -m quantlab.dashboard.history_audit \
  --input "$AUDIT_JSON" --out "$PRIVATE_DIR/history-audit.html"
```

Choose a new filename in an existing private directory outside Git, synced folders and the QuantLab archive. The exporter writes a single owner-only file and refuses to replace an existing file. It checks the ten symbols, XNYS session count, capture references, qualification states and comparison counts before rendering selected fields. Keep the JSON and original evidence for replay. Rendering cannot authenticate a supplied summary, approve a study or update the archive.

## Reading the page

- **Overview** always covers all ten ETFs. EODHD coverage and second-source comparisons are separate. Each expected session counts once per ETF. A complete set of prices may still lack an independent comparison.
- **Pilot and capture blockers** lists the SPY, IEF and BIL pilot decision separately from each EODHD snapshot. An individual fund can appear aligned while the pilot remains blocked.
- **Price evidence** sorts initially by the number of close gaps exceeding 1 bp. The scale stays fixed when filtering. Choose Coverage gaps to find funds missing at least one comparison. Choose Price conflicts to see funds with at least one close gap over 1 bp or an opposite price move, including funds with partial coverage. A dash marks an unavailable comparison. A measured zero is different.
- **Evidence labels** describe the closing-price comparison only. Missing means no comparable closes. Partial means some closes were compared. Full coverage shows Disputed when a close gap exceeds 1 bp or price returns move in opposite directions. Otherwise it shows Aligned. These labels give no probability of accuracy. They cannot establish independence or select the correct close.
- **Fund details** open by selecting the row or pressing Enter. On a phone, use All funds to return. Review the next step and expand the remaining blockers. Source identifiers pin the EODHD snapshot and receipt. Raw inventory comparisons cannot supply missing paired adjusted returns. An adjusted return requires two adjacent sessions. A gap at one close can affect two returns.
- **Cash flags** and **backward adjustment flags** apply the same 1 bp threshold to two distribution conventions. A smaller discrepancy under one convention cannot verify the underlying action or override a price conflict.
- **Evidence for opposite moves** counts unique fund dates and groups differences above half a cent by the strongest available observation. A direct observation at both ends still requires authentication.
- **Payment dates matched** counts agreement on in-window issuer entitlements after the first close. The denominator can differ from provider distributions. [Issuer action coverage](P9_ACCOUNTING.md) can remain conditional even if every payment date matches. Payment timing stays withheld if any date is disputed or the ledger is blocked.
- **Peak cumulative drift** is the largest absolute difference between provider adjusted growth and issuer ex-date reinvestment, with its sign retained. Compare the peak date and ending drift. A series with no daily flag can still exceed 1 bp cumulatively. Older summaries lack these fields. Regenerate the audit to include them.

With JavaScript disabled, follow the ticker links to the ten static panels. The interactive view adds filters, ordering, a light theme and a single selected panel. No network connection is needed.

## Tests

Use the [offline browser setup](tests/browser/README.md) and run these checks from the checkout root. The standalone Chrome script uses an invented report at 1360, 1024, 390 and 320 pixels. It checks keyboard and touch selection, filters, sort order, missing data, themes, layout and network isolation.

```sh
uv run --locked --offline python -m unittest discover -s tests -p 'test_history_audit_dashboard.py'
QUANTLAB_TEST_PYTHON="$(uv run --locked --offline python -c 'import sys; print(sys.executable)')" \
  node tests/browser/history_audit.cjs
```
