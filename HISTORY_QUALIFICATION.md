# Qualify a historical dataset

This read-only check asks whether **one verified snapshot** passes the common ten-fund quality checks. It neither creates a portfolio study nor grants permission for one. Use the private [snapshot workflow](HISTORY.md) and keep every distinct retrieval separate, even when the requested cutoffs match.

```sh
export QL_HOME="$HOME/.quantlab"
uv run --locked --offline python -m quantlab history qualify "$SNAPSHOT_SHA256"
uv run --locked --offline python -m quantlab history qualify "$SNAPSHOT_SHA256" --events "$EVENTS_DIR"
```

The first command diagnoses missing evidence. Supply the [independent event records](HISTORY_EVENTS.md) for a full check. Keep the report, the external event record and its original files private. The report binds the price snapshot ID and external evidence hash. Rerun with the same files and software revision to reproduce it.

| Result | Meaning |
|---|---|
| JSON `PASS`, exit 0 | All ten funds and the shared panel pass the automated checks for the stated window. |
| JSON `BLOCKED`, exit 2 | Inspect `blockers`, each fund’s `blockers`, `price_flags`, `volume` and `independent_events`. Missing evidence counts as a blocker. |
| Error, no qualification report | Investigate invalid arguments, files, hashes or replay failures. Treat every nonzero exit or absent report as a stop. |

## What must pass

1. **Identity and timing.** Replay every source, normalized object and manifest under the [snapshot checks](HISTORY.md#capture-and-replay). Reassess older captures under current checks. Require a known retrieval time, one confirmed New York retrieval day across groups and no unresolved receipt flags. Record the actual UTC retrieval time as a TOML datetime, such as `retrieved_at_utc = 2026-12-11T22:00:00Z`, above `[settings]`. Never invent a missing timestamp.
2. **Coverage.** Start at the [shared first close](HISTORY_COVERAGE.md) on May 30, 2007 and end at the pinned cutoff. Require at least one return and exactly one bar per XNYS session per fund, with no unexpected dates or repeated OHLC and volume histories across symbols. Flag a whole column of identical raw or adjusted closes on matching dates across funds, even when the other columns differ. This screen requires at least two dates. Investigate a match before assuming a ticker was copied. A missing close cannot shorten the window or be bridged. Earlier findings remain visible in `current_assessment` and do not disqualify a later window on their own.
3. **Cash, splits and returns.** The opening close sets the baseline. Check all subsequent ex-dates through the cutoff. Require complete independent ledgers and reconciliation of every adjacent return, even when the provider reports no actions. Paired Marilux exports without native action records can qualify via independent evidence. Unresolved native discrepancies, issuer schedule gaps crossing the window, large moves, or return and adjustment-factor gaps over 1 bp block the fund. A possible adjustment convention explains a flag without clearing it.
4. **Paired prices.** The Marilux check expects the standard split-and-dividend export anchored to the latest price. Within a bar, the adjusted open, high and low must follow the adjusted-to-raw close ratio. For a timely delivery, compare all four terminal prices directly with their raw USD values. A series rescaled by a constant can otherwise preserve every return. Relative differences above 1 bp block qualification. `price_flags` identifies each date, reason and affected field.
5. **Share units.** For Marilux, multiply each raw volume by every later new/old split ratio in the window. Compare the exact result with the original adjusted volume. Apply each split only to earlier sessions. Follow the existing importer’s whole-share rule before February 23, 2026. Require retrieval before the next XNYS open to bound the split schedule. A missing or late retrieval time prevents verification of the terminal anchor and volume basis. Volume checks cannot pass on a gapped window, even if unexpected rows bring the count back up. EODHD reports post-split shares and remains blocked pending [independent as-traded conversion](DATA.md#when-to-change-feeds) through retrieval.

A pass cannot authenticate an issuer transcription, prove publication timing or close a discrepancy from a separate [provider comparison](market/README.md#reproduce-a-discrepancy-review). Reconcile those findings and confirm symbol continuity, usage rights and the intended study separately. The report always sets `research_authorized` to `false`.
