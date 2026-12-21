# P15 · Research workspace

Use the workspace to trace a question from the [combined review](STUDY_REVIEW.md) through approval, registration and replay. The index shows the two questions independently. Every export is a dated snapshot of the available inputs. It never downloads data, registers a study or starts a new run.

## Interactive ETF backtesting

Start the studio from the [checkout](README.md#interactive-etf-backtesting). It listens only on 127.0.0.1 and prints a local address. Omit `--open-browser` to choose a browser yourself. The studio uses your Mac’s verified projection and quality snapshot. No provider request or account credential is needed.

1. Find funds by ticker or name. The list contains addressable US ETF listings with started histories. Search results show each fund’s first and last positive closes. Include up to 12 ETFs across both columns. **Use overlapping dates** sets the latest start and earliest end across selected funds. These are outer limits only. Inside the range there may be missing sessions, invalid prices or unresolved events. The studio checks these at run time.
2. Give the comparison a name and enter weights in percent. Each column must total exactly 100%. Use zero in one column to hold a fund only in the other. Set the start and end to NYSE sessions. Choose buy and hold, monthly, quarterly or annual rebalancing separately for each column. Set initial dollars and trading costs per leg in basis points.
3. **Run backtest** checks one common calendar, reconstructs distributions and splits and saves the settings, pinned inputs, warnings and both ledgers locally. A blocked period shows the specific gaps without a score. An invalid source or malformed request can fail before a receipt is created. Reload when the source advances during editing. Restart the studio if you change code revisions while it is open.
4. **Reopen** restores the settings and recomputes the saved result against its original pin, even if the archive has changed. Check the response count at capture above the report, especially if it differs from the current archive. Editing or selecting another saved comparison hides the previous result. Running again uses the current source. The suggested name follows the funds and portfolio schedule until you enter your own name. Use **Download offline report** for a private, read-only HTML copy. The downloaded page alone cannot replay the inputs.

The default example repeats the [P16 engineering comparison](ROADMAP.md#first-backtest). A simulation is exploratory. The results reflect the chosen period, surviving data and single-provider event assumptions. Do not treat repeated edits as independent studies.

Keep `~/.quantlab/history/exploration-p17/pins` and `runs` together. The library uses private, content-addressed files. Identical receipts share a run ID. Back up both directories and verify recovery separately. The original R5 recovery proof covers the P16 example only.

To use another private library pass `--out PATH`. Use `--database PATH --quality-snapshot PATH` for a custom projection, or `--bundle PATH` to limit selection to a saved v2 pin. A D5 bundle additionally requires its independent `--handoff-sha256 DIGEST`. A saved run can be reopened when live inputs are unavailable. A fresh run requires a verified current source.

## Find funds by date coverage

Select dates and open **Find funds by date coverage**. Choose **Screen these dates** and filter by ticker, venue, currency or status. Add funds to the comparison and set weights. Choose **Check portfolio eligibility** before running. A candidate can still have action or identity conflicts. A structural exclusion may be outside the requested period. The exact check applies the reviewed cleaning rules to the selected panel. [Checkpoint comparison and preflight](P55_COVERAGE.md)

## Compare a batch

Open **Compare a batch** in the interactive studio. Enter a short question. Fill in the usual settings for a comparison and add it to the batch. Change the variant name and portfolio schedule or weights, then add the next case. Use 2–12 unique variants with the same combined symbols, benchmark, dates, starting dollars and fees. Use separate batches for different costs.

Preview coverage before scoring. A gap in the shared panel blocks every case. Check the flagged dates and events. Run to save the batch or its blocked reasons. Reopen a saved batch to recompute on the original data. Editing settings and running again uses the currently selected source. See [batch recovery and examples](P54_BATCHES.md).

## Inspect a saved ETF comparison

The exploratory view runs separately from Q1 and Q2. Follow the [CLI example](README.md#inspect-the-exploratory-workspace) and open the resulting HTML file directly. It loads no remote resources. The page includes portfolio paths, assumptions, source identifiers and hashes, so keep it private.

Select wealth, drawdown, cumulative turnover or cumulative costs. Move across the chart, tap a close or use the slider with arrow keys. The chart shows each day's trading costs and gross amount traded when a trade occurs. Select a prior high, drawdown low or recovery date in the table to move directly to that close on the drawdown chart. Initial cash refers to the starting balance before entry costs. The table always covers the full period. The series uses one step per common trading session. Turnover includes the initial purchase and both sides of every rebalance. The recovery date follows the worst drawdown. Open means that the portfolio did not regain its peak by the last close.

Use the current R3 run receipt with its original local or D5 bundle. The exporter checks the source, window, warning list, fixed allocation settings and every line of the replayed ledgers. A valid blocked receipt yields a page with the reasons and exits 2. A data check without a run shows no score. Altered receipts and mismatched pins fail before publication. The original pre-handoff receipt is handled only by the recovery verifier below. The exploratory workspace cannot authorize a formal study.

## Reproduce the first exploratory comparison

The first package has two receipts, the original local pin and a verification record. The separate D5 handoff has the same dataset and a quality report bound to its exact restored snapshot. Use the package directory directly under `~/.quantlab/recovery` and the SHA-256 of `verification.json` retained in the private attempt log. Do not take the expected digest from the copy under test. Use a clean, trusted checkout and a new private output path outside the recovery directories.

```sh
umask 077
audit_comparison() { uv run --locked --offline python -IB collector/backup/audit_exploration.py "$@"; }
audit_comparison --package "$PACKAGE" --sha256 "$PACKAGE_SHA256" --out "$WORK/local.json"
# After the scheduled research snapshot covers both packages
audit_comparison --package "$PACKAGE" --sha256 "$PACKAGE_SHA256" --restore --out "$WORK/recovered.json"
```

`LOCAL_VERIFIED` requires a matching replay and [independent share accounting](src/quantlab/explore_audit.py) for both original and D5 inputs. The independent account reads raw closes, distributions and split terms. It solves post-cost allocations iteratively and checks every trade, wealth, drawdown, recovery, rolling comparison and hash. The original comparison uses a fixed pair of surviving funds. Replaying it is one question and introduces no new investment evidence.

`RESTORE_VERIFIED` additionally requires the current verified research snapshot, both exact file inventories and a selective encrypted restore of all ten files. The verifier only reads the two packages from the restored snapshot during replay. It runs code from the trusted checkout, removes temporary copies and rejects a changed checkpoint. It uses the existing Mac backup credentials. It does not start backup or collection jobs. If coverage is incomplete, wait for the next successful scheduled backup. Keep the new proof separate from the original receipts.

If the live packages are unavailable, add `--vault-only` to the restore command. Keep the original package path and independent digest. This mode still requires the current verified Mac backup checkpoint and vault credentials. It obtains the package plan from the encrypted snapshot, verifies the pin before selecting the handoff and checks space against the snapshot listing. It never writes files back to the live archive. The proof records `live_files_checked: false`. Ordinary `--restore` also requires both live packages to match the protected inventory. Both modes reject a dirty checkout or a revision change during verification.

## Try the offline examples

From the checkout with the cached research environment, choose a new private directory outside Git and cloud sync.

```sh
umask 077
WORK="$(mktemp -d "$HOME/quantlab-workspace.XXXXXXXX")"
workspace() { uv run --locked --offline python -IB -m quantlab.workspace "$@"; }
workspace --demo mixed --out "$WORK/practice"
workspace --demo complete --out "$WORK/results"
workspace --demo review --out "$WORK/investigation"
```

Open each folder’s `index.html`. In practice, Q1 lacks split evidence while Q2 is ready for owner review. Switch questions and follow the evidence links. The designer exports only a draft. In results, open each comparison separately to inspect the eight ledger summaries. The investigation demonstrates a failed Q1 replay and a Q2 price disagreement. All examples use invented inputs. The status labels simulate workflow states. The accounting engines calculate the example results. The [archive tests](tests/test_study_bridge.py) separately exercise actual registration, execution and replay on temporary data.

## Read a private review

Generate the [Wave 1 bundle](STUDY_REVIEW.md#reproduce-the-report) on a clean checkout. Supply the same issuer directory and supplemental records that went into the bundle. The example assumes the variables from that guide. Omit any supplemental folders omitted in the original review.

```sh
inputs=(--bundle "$OUT/evidence" --events "$ISSUERS"
        --extra-events "$base/pilot-20261211/delivery"
        --extra-events "$base/inception-spy-20261211/delivery"
        --extra-events "$base/inception-ief-20261211/delivery"
        --extra-events "$WEEK" --extra-events "$IEF_RECEIPT")
workspace "${inputs[@]}" --out "$WORK/current"
(cd "$WORK/current" && shasum -a 256 -c SHA256SUMS)
```

Add `--registry PATH` for a trusted [registry index](REGISTRY.md) and `--command PATH` for the [Treasury command center](P10_COMMAND_CENTER.md) exported with the same snapshot, qualification and selected IDs. Both links point to local files outside the workspace. Keep them in place. They provide context only. The combined evidence page is generated inside the workspace.

The exporter checks the completion marker and reproduces all five evidence files from the archive and supplied issuer records, including route-specific holds. The original checkout and timestamp remain source metadata. The workspace records the revision that performed the replay. A checksum detects changed files but cannot authenticate their author. Use only trusted local bundles. An older checkout can supply evidence when every byte still reproduces. A failed check stops export. Refresh the original review when evidence changes.

- Exit 0 means the export succeeded with no outstanding blocking status, or a synthetic example was created. Only the owner can approve and authorize execution.
- Exit 2 still writes the workspace. Inspect both statuses separately. Without a bundle both show `MISSING`. `BLOCKED` includes additional evidence holds even after qualification passes.
- Exit 1 means a failed input or publication check. Discard any partial export without a valid `SHA256SUMS`. Choose a fresh output name on every attempt.

## Design Q2

Choose Q2 and open the designer. Adjust SPY percentages, initial cash, fees, slippage and the rolling window. Use **Download draft** and save it privately. Check the file with the same engine used at registration.

```sh
designer() { uv run --locked --offline python -IB -m quantlab.workspace_designer "$@"; }
designer --draft "$WORK/q2-draft.json" > "$WORK/config.json"
```

For an eligible handoff, after separate owner approval of a [general release](RESEARCH.md#publish-and-verify), add `--release "$DATASET"` to the draft check to emit a blank plan instead. The checker replays the release and checks the qualification, snapshot, window, profile, revision and weights. Practice downloads cannot be bound. Keep the [exact Q2 proposal](RESEARCH_AGENDA.md#q2-draft-for-owner-review) for this comparison. An edited variant needs its own question and study. Q1 and registered plans are read-only.

## Track decisions and replay

Select only the IDs that exist. Start with a release. Add its registration once verified and its result only after separate owner authorization and execution through the [Q1](P10_COMMAND_CENTER.md#decision-workflow) or [Q2](RESEARCH.md#register-and-run) commands. Use the original clean revision and locked environment for replay. A hold on one question leaves the other available.

```sh
workspace "${inputs[@]}" --q1-release "$RELEASE" --q1-registration "$Q1_REG" \
  --q1-study "$Q1_STUDY" --out "$WORK/treasury"
workspace "${inputs[@]}" --q2-release "$DATASET" --q2-registration "$Q2_REG" \
  --q2-study "$Q2_STUDY" --out "$WORK/equity"
```

`handoff.json` preserves the evidence and result fingerprints. Verified result pages link to the original receipt bytes. Use the receipt’s ledger IDs with the original replay commands. Failed replay withholds the result. A Q2 `REVIEW` shows both paths for diagnosis and withholds a conclusion. The workspace also reports `REVIEW` if the paths disagree on a primary gap's direction, including a tie on only one path. The original receipt retains the general runner’s status. Q1 uses the exact 5 bp decision and keeps 15 bp separate. Q1 adjusted returns and Q2 reconstructed returns cannot be ranked against each other.

Keep the private originals and the locked code for replay. Follow [P15.5 recovery and delivery](P15_OPERATIONS.md) after the first live general receipt enters backup.
