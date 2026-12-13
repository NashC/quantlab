# Qualify a historical dataset

Use [individual ETF checks](ETF_QUALIFICATION.md) for a per-fund decision with cross-provider prices and [current action decisions](ACTION_CORRECTIONS.md). The snapshot report below remains reproducible against the original inputs. Publication also checks for unresolved or changed terms and approvals predating applicable action decisions.

This read-only check evaluates **one verified snapshot** for a specified group of funds and a fixed session window. The default covers all ten ETFs. Study registration is a separate decision. Use the private [snapshot workflow](HISTORY.md) and keep every distinct retrieval separate, even when the requested cutoffs match.

```sh
export QL_HOME="$HOME/.quantlab"
uv run --locked --offline python -m quantlab history qualify "$SNAPSHOT_SHA256"
uv run --locked --offline python -m quantlab history qualify "$SNAPSHOT_SHA256" --events "$EVENTS_DIR"
```

The first command diagnoses missing evidence. Supply the [independent event records](HISTORY_EVENTS.md) for a full check. Keep the report, the external event record and its original files private. The report binds the price snapshot ID and external evidence hash. Rerun with the same files and software revision to reproduce it.

| Result | Meaning |
|---|---|
| JSON `PASS`, exit 0 | Every selected fund and the shared panel pass the automated checks for the stated window. |
| JSON `BLOCKED`, exit 2 | Inspect `blockers`, each fund’s `blockers`, `price_flags`, `volume` and `independent_events`. Missing evidence counts as a blocker. |
| Error, no qualification report | Investigate invalid arguments, files, hashes or replay failures. Treat every nonzero exit or absent report as a stop. |

## Qualify a study window

Choose the funds and dates from the proposed study. For the [Treasury substitution study](PORTFOLIO_STUDY.md), save the report privately and review it before creating any approval.

```sh
umask 077
uv run --locked --offline python -m quantlab history qualify "$SNAPSHOT_SHA256" \
  --symbols SPY IEF BIL --start 2007-05-30 --through 2026-12-11 \
  --events "$EVENTS_DIR" > "$PRIVATE_DIR/three-fund-qualification.json"
```

- Specify each supported ETF once. The defaults are all ten symbols, the shared May 30, 2007 opening close and the capture cutoff. Both dates must be XNYS sessions within the selected funds’ lifetimes. Missing observations and missing evidence for any requested fund block the release.
- The top-level `funds`, `panel`, `start` and `through` describe the requested scope. The complete snapshot stays in `current_assessment`. Snapshot integrity, retrieval consistency and source identity still apply across the capture. A copied requested series can match an excluded fund and trigger review. Run staged inventory comparisons separately.
- When the window ends before the capture cutoff, price adjustment levels must still agree at the capture's final close. Require independent split evidence through that cutoff. The later ratios in `later_split_ratios` affect the volume check only. Return reconciliation ends at the requested close.
- Windows covering June 9, 2005 also check the [EEM, EFA and IWM splits](HISTORY_EVENTS.md#additional-safeguards).

## Approve and replay a dataset release

Generate the qualification report from the exact snapshot and independent evidence directory the owner intends to review. Save it in a private location with the evidence files and the checkout revision and lockfile.

```sh
umask 077
export QL_HOME="$HOME/.quantlab"
uv run --locked --offline python -m quantlab history qualify "$SNAPSHOT_SHA256" \
  --events "$EVENTS_DIR" > "$PRIVATE_DIR/qualification.json"
```

A blocking exit or any status other than PASS stops the approval. After reviewing the passing report, the owner creates a private JSON approval file with these fields. Replace the example values with the actual UTC decision time, full snapshot ID, and SHA-256 of the exact report bytes. Compute the report hash with `shasum -a 256 "$PRIVATE_DIR/qualification.json"`.

```json
{
  "schema_version": 1,
  "decision": "approve",
  "approved_at_utc": "2026-12-13T15:30:00Z",
  "snapshot_sha256": "FULL_SNAPSHOT_SHA256",
  "qualification_sha256": "FULL_QUALIFICATION_SHA256"
}
```

```sh
uv run --locked --offline python -m quantlab history release "$SNAPSHOT_SHA256" \
  --events "$EVENTS_DIR" --approval "$PRIVATE_DIR/approval.json"
uv run --locked --offline python -m quantlab history verify-release "$RELEASE_SHA256" \
  --events "$EVENTS_DIR"
```

For a scoped report, hash that exact report and repeat its scope options on `history release`, for example `--symbols SPY IEF BIL --start 2007-05-30 --through 2026-12-11`. A changed symbol set or date range requires a new approval. The full release ID pins the approval file and its timestamp, the snapshot and normalized history, the reviewed report, the evidence manifest, and the qualified dates and symbols. Replay recovers the scope from the archived report, verifies the original bytes and reruns qualification against the original evidence. The operator uses the private OS account to publish the owner's decision. The study has its own [registration and eligibility checks](PORTFOLIO_STUDY.md).

Approval must follow snapshot capture and receipt of all independent documents in the pinned evidence manifest, including supplemental schedules. Publication and replay both check this chronology. A scheduled distribution needs confirmation when its ex-date falls after the opening close and through the selected cutoff. Earlier scheduled dates alone do not block the window.

## What must pass

1. **Identity and timing.** Replay every source, normalized object and manifest under the [snapshot checks](HISTORY.md#capture-and-replay). Reassess older captures under current checks. Require a known retrieval time, one confirmed New York retrieval day across groups and no unresolved receipt flags. Record the actual UTC retrieval time as a TOML datetime, such as `retrieved_at_utc = 2026-12-11T22:00:00Z`, above `[settings]`. Never invent a missing timestamp.
2. **Coverage.** Use the selected window, defaulting to the [shared first close](HISTORY_COVERAGE.md) on May 30, 2007 through the pinned cutoff. Require at least one return and exactly one bar per XNYS session per fund, with no unexpected dates or repeated OHLC and volume histories across symbols. Flag a whole column of identical raw or adjusted closes on matching dates across funds, even when the other columns differ. This screen requires at least two dates. Investigate a match before assuming a ticker was copied. A missing close cannot shorten the window or be bridged. Earlier findings remain visible in `current_assessment` and do not disqualify a later window on their own.
3. **Cash, splits and returns.** The opening close sets the baseline. Check all subsequent ex-dates through the cutoff. Require complete independent ledgers and reconciliation of every adjacent return, even when the provider reports no actions. Paired Marilux exports without native action records can qualify via independent evidence. Unresolved native discrepancies, issuer schedule gaps crossing the window, large moves, or return and adjustment-factor gaps over 1 bp block the fund. A possible adjustment convention explains a flag without clearing it.
4. **Paired prices.** The Marilux check expects the standard split-and-dividend export anchored to the latest price. Within a bar, the adjusted open, high and low must follow the adjusted-to-raw close ratio. For a timely delivery, compare all four terminal prices directly with their raw USD values. A series rescaled by a constant can otherwise preserve every return. Relative differences above 1 bp block qualification. `price_flags` identifies each date, reason and affected field.
5. **Share units.** For Marilux, multiply each raw volume by every later new/old split ratio in the window. Compare the exact result with the original adjusted volume. Apply each split only to earlier sessions. Follow the existing importer’s whole-share rule before February 23, 2026. Require retrieval before the next XNYS open to bound the split schedule. A missing or late retrieval time prevents verification of the terminal anchor and volume basis. Volume checks cannot pass on a gapped window, even if unexpected rows bring the count back up. EODHD reports post-split shares and remains blocked pending [independent as-traded conversion](DATA.md#when-to-change-feeds) through retrieval.

A pass cannot authenticate an issuer transcription, prove publication timing or close a discrepancy from a separate [provider comparison](market/README.md#reproduce-a-discrepancy-review). Reconcile those findings and confirm symbol continuity, usage rights and the intended study separately. The report always sets `research_authorized` to `false`.

## Replay decisions at release

When a snapshot has confirmed action decisions in scope, the version 3 release receipt pins their correction IDs by fund. Publication checks the current heads under the history write lock. Verification replays the recorded versions and evidence even after another revision arrives. Releases without applicable decisions retain the version 2 format. A successful historical replay establishes the contents of the earlier release. Check current decisions before new research.
