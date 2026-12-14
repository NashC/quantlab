# Review the first two ETF studies

Run one offline check to decide where to spend review time. It compares the proposed [Treasury study](PORTFOLIO_STUDY.md) with the data requirements for a separate [fixed SPY/BIL allocation study](RESEARCH.md). Both use the May 30, 2007 to December 11, 2026 window. No historical portfolios are scored. The report cannot acquire data, approve a dataset, register a study or alter a vendor series.

## December 14, 2026 replay

**Both routes are blocked.** The [December 13 capture](P14_OPERATIONS.md) has all 4,917 closes per fund. The archive matches one original pair and contains no other complete three-fund delivery for the window. Both transfer completion times remain unknown.

| Check | Evidence and next action |
|---|---|
| Shared receipt | Check original completion records. Use the [replacement exception](HISTORY_ACQUISITION.md#replace-an-unreceipted-pair) only if a fresh free pair would help. Never substitute a quarantine event or import time. |
| [Split evidence](SPLIT_HISTORY.md) | Two flagged SPY histories leave 4,666 sessions unverified in the six-record review. Investigate the price flags or obtain dated evidence for the trust units. Broader evidence covers IEF and BIL diagnostically. The primary issuer record still lacks split support for 14,747 fund-sessions across the three funds. |
| [Cash](P14_ACTIONS.md) | The omitted September 4, 2007 IEF payment changes one-day economic return by 39.648443 bp. Confirm that any replacement actually includes the adjustment. The other 19 recorded differences fit printed precision, with a maximum daily effect of 0.004259 bp. |
| [Prices](P14_PRICES.md) | Five of 268 differing quotes affect ex-date reinvestment under common issuer cash. Start with IEF on September 4 and November 1, 2007. Neither endpoint differs. Review interim marks for drawdown sensitivity. |
| SPY/BIL only | The largest raw gap is SPY on June 12, 2009. The fixed allocation check flags 40 SPY and eight BIL dividend comparisons against the EODHD pilot. Recheck with verified split units before adjudicating each date. These flags and the staged Marilux cash findings compare different inputs. |

A new receipt alone would leave several blockers. Leave each study unscored until its own qualification, approval, registration and replay requirements are met.

## First-study qualification follow-up

On December 14, Chrome showed both original Marilux ZIPs in Downloads on December 13. The download list provided the day only. macOS prevented a read-only query of the underlying local records. The three-fund snapshot's original ZIP names and digests match its staged inventory. The local files could not be reread during the Chrome check. The older SPY/BIL snapshot is a separate provenance candidate with its own originals. Its offline provenance replay found both completion fields unset. The archive contained two paired price snapshots, both without reviewed transfer receipts. The owner’s Terminal retry reached Chrome verification and produced no receipt. Reopen the [original transfer check](HISTORY_ACQUISITION.md#recover-transfer-evidence) when the original records are accessible. Preserve the original ZIPs and avoid treating file dates, Chrome day labels or the earlier quarantine records as completion times.

For SPY trust units, use CUSIP **78462F103** and request an explicit covered interval, including confirmation of any interval without forward splits, reverse splits or stock distributions that changed the unit count. An exchange search needs the American Stock Exchange and NYSE Alternext records through February 23, 2009, followed by NYSE Arca from February 24. The sponsor or trustee is the direct route to one dated statement spanning both venues. The catalog lists action types, but coverage of the full early listing period and access still need confirmation. [SPY prospectus filed in 2009](https://www.sec.gov/Archives/edgar/data/884394/000095012309003326/y01192be485bpos.htm) · [State Street SPY fund record](https://www.ssga.com/us/en/intermediary/etfs/state-street-spdr-sp-500-etf-trust-spy) · [NYSE Corporate Actions](https://www.nyse.com/data-products/catalog/corporate-actions-for-nyse-group-listings)

The existing [SPY NAV corroboration](SPLIT_HISTORY.md) and vendor history leave the independent split gap open. The [Treasury-reserve fallback](RESEARCH_AGENDA.md#treasury-reserve-fallback) avoids that dependency. It cleared the automated coverage and sensitivity checks for BIL and IEF. Its two machine blockers both point to the same missing reviewed Marilux receipt. The owner still needs to review the provenance, terms and independence of the EODHD split evidence if a recheck passes. A scoped pass here leaves both original studies' separate findings in place. [EODHD data methodology](https://eodhd.com/help/methodology) · [Marilux terms](https://marilux.dev/en/terms)

## 2025 SPY/BIL feasibility

The proposed study compares 80% SPY and 20% BIL with 60% SPY and 40% BIL, each held from the December 31, 2024 entry close through the December 31, 2025 close. The most recent completed calendar year fixed the dates before checking inputs. This is a separate scope from the 2007–2026 fixed-allocation question.

| Check | December 14 result |
|---|---|
| Price coverage | Both archived Marilux pairs and both EODHD SPY captures cover the scope. All 251 regular closes per fund match exactly between the selected feeds. The paired adjustments and terminal anchor passed. |
| Original delivery | Both Marilux pairs still lack verified completion times for their raw and adjusted ZIPs. Verify one eligible pair using the [provenance audit](HISTORY_ACQUISITION.md#recover-transfer-evidence). |
| SPY reference | The two long EODHD receipts have the same five return-gap flags, dated September 19, 2008, March 20, 2009, December 18, 2015, December 21, 2018 and March 20, 2020. Those dates precede the 2025 window. The current gate requires review at the receipt level and still holds both references. [Adjustment diagnostics](P13_ACTIONS.md#cross-check-without-supplying-the-cash-amounts) |
| Split and cash evidence | With issuer evidence alone, both funds lack eligible split coverage for all 250 return intervals. The optional EODHD reference route covers BIL, subject to confirming source independence. SPY still lacks eligible split evidence for all 250 intervals. Its four 2025 dividend differences fit displayed rounding under the conditional no-split diagnostic. Recheck them on verified share units. [Split evidence](SPLIT_HISTORY.md#check-historical-share-units-against-issuer-nav) |

The original pilot, the older Marilux pair with that pilot, and the warehouse-selected reference all returned `BLOCKED` with exit 2 and no approval template. The issuer-only control also returned `BLOCKED`. Resolve the SPY receipt flags through reviewed ingestion or select an eligible replacement covering the full 2025 window. Obtain eligible SPY split evidence across the 250 intervals and recover the paired transfer receipts before running a portfolio. Another capture from either provider retains its original source identity.

To repeat the checks, set `LATEST` and `OLDER` to the two archived Marilux snapshot IDs, `PILOT` to the archived EODHD pilot snapshot ID, and `ISSUERS` to the reviewed issuer folder. Set `PIN` to a verified warehouse pin for this precise scope and use a private output directory. The first check measures issuer-only coverage. The next three exercise the optional clean reference split route.

```sh
umask 077
export QL_HOME="$HOME/.quantlab"
OUT="$(mktemp -d "${TMPDIR:-/tmp}/quantlab-study-2025.XXXXXXXX")"
check_2025() {
  uv run --locked --offline python -B -m quantlab research check \
    --symbols SPY BIL --start 2024-12-31 --through 2025-12-31 --profile buy_and_hold \
    --events "$ISSUERS" "$@"
}
check_2025 --snapshot "$LATEST" --reference "$PILOT" > "$OUT/issuer-only.json"
check_2025 --snapshot "$LATEST" --reference "$PILOT" --reference-splits > "$OUT/pilot.json"
check_2025 --snapshot "$OLDER" --reference "$PILOT" --reference-splits > "$OUT/older.json"
check_2025 --snapshot "$LATEST" --warehouse-pin "$PIN" --reference-splits > "$OUT/warehouse.json"
```

Read each report's `inputs`, `funds`, `sensitivity` and `approval_template`. A complete raw-close comparison and usable action coverage are distinct checks. Expected exit 2 records a completed block. A qualification error or missing report requires a rerun.

## Reproduce the report

Select one archived three-fund Marilux group, the original three-fund EODHD pilot and the same reviewed issuer folder for both checks. Use the IDs from the private [P14 records](P14_OPERATIONS.md). Supply the two short EODHD delivery folders from [split history](SPLIT_HISTORY.md) as `WEEK` and `IEF_RECEIPT`. The command below includes the three longer deliveries. Store results outside the checkout and archive.

```sh
umask 077
export QL_HOME="$HOME/.quantlab"
OUT="$(mktemp -d "$HOME/quantlab-study-review.XXXXXXXX")"
base="$QL_HOME/providers/eodhd/historical"
uv run --locked --offline python -B -m quantlab.study_review \
  --snapshot "$SNAPSHOT" --reference "$EODHD_SHA256" --events "$ISSUERS" \
  --extra-events "$base/pilot-20261211/delivery" \
  --extra-events "$base/inception-spy-20261211/delivery" \
  --extra-events "$base/inception-ief-20261211/delivery" \
  --extra-events "$WEEK" --extra-events "$IEF_RECEIPT" \
  --paired-inventory "$NEW_PRICE_INVENTORY" --dividend-inventory "$MARILUX_INVENTORY_SHA256" \
  --reference-splits --bundle "$OUT/evidence" > "$OUT/review.json"
```

The optional `--bundle` creates a fresh private directory. It includes the full JSON, an offline HTML page, a separate provenance audit and dated `Q1.json` and `Q2.json` reports. Each report binds its own qualification, the combined digest, the checkout fingerprint and the applicable follow-ups. An item’s number refers to its position in the combined review. Open the two reports independently. Check the completion marker with `(cd "$OUT/evidence" && shasum -a 256 -c SHA256SUMS)`. A missing checksum file, changed checkout during generation or failed check invalidates the handoff. Retain the original evidence separately.

- Exit 2 means at least one route is blocked. Read each route's status independently. Exit 0 means both are eligible for owner review. Exit 1 or a missing report means the check failed. For the page alone, replace `--bundle "$OUT/evidence"` with `--html "$OUT/Study-review.html"`. It requires a fresh filename and includes the canonical JSON digest.
- `treasury` contains the exact scoped qualification. Its digest must match the [Treasury preflight](P10_COMMAND_CENTER.md). `fixed_spy_bil` is a fresh two-fund buy-and-hold check. Only that route can use `--reference-splits`. The option requires verification of vendor independence before approval. Supplemental folders only inform the split review.
- `routes` records the underlying qualification separately from additional review holds. Missing reviewed receipts, contradictory in-scope splits and unresolved distribution findings can hold an affected route. An open or corrected original action can still prevent release. Preserve every underlying finding even when a higher-impact issue is handled first.
- `priorities` is an ordered list of follow-ups. Use the detailed reports for receipt hashes, source flags, affected portfolios, proposal versions and all dates. The combined split view can narrow a request without qualifying the primary ledger. `quotes` orders endpoint disputes first, then reinvestment dates by the spread in shares acquired, followed by unknown and interim dates. The quote ranking is conditional on issuer cash and common splits.
- Both inventory IDs together enable the [cash comparison](P14_ACTIONS.md). This diagnostic requires the original pilot cutoff and the matching price ZIP pair. For a later replacement capture omit both inventory IDs and verify its adjustment basis separately. Omitting both disables that diagnostic. The [provenance audit](HISTORY_ACQUISITION.md#recover-transfer-evidence) checks the shared archive. Browser transfer matching is a separate explicit option there. No command here reads the browser or spends quota.

## Test decision sensitivity on invented prices

Run `uv run --locked --offline python -B -m quantlab.decision_sensitivity` to exercise the decision code alone. Four paths vary one shared SPY trough and one IEF exit. The candidate and comparator see the same quotes on every path. Each path runs all four allocations at both fees through the portfolio engine. Only 5 bp determines the synthetic decision.

The screen compares the minimum and maximum of the paired drawdown relief and growth cost with the [inclusive thresholds](PORTFOLIO_STUDY.md#decision). Mixed bounds can be inconclusive even when every individual path misses a different requirement. The rehearsal also counts observed decision changes holding the other quote fixed. These invented cases test the logic. They establish no historical uncertainty interval. Reserve any historical decision analysis for an authorized, replayed comparison.
