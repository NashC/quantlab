# P15 · Research workspace

Use the workspace to trace a question from the [combined review](STUDY_REVIEW.md) through approval, registration and replay. The index shows the two questions independently. Every export is a dated snapshot of the available inputs. It never downloads data, registers a study or starts a new run.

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
