# Research readiness

Check what still blocks the Treasury comparison and the status of the weekly trend experiment. The report runs offline and writes only to standard output. Save the HTML outside the checkout and outside synchronized folders. Each export reflects the inputs available at generation time.

```sh
umask 077
export QL_HOME="$HOME/.quantlab"
uv run --locked --offline python -m quantlab readiness \
  --snapshot "$SNAPSHOT_SHA256" --events "$EVENTS_DIR" > "$PRIVATE_DIR/readiness.html"
```

Choose one full SHA-256 ID. Use the same evidence directory for each step. Substitute the following options for `--snapshot "$SNAPSHOT_SHA256"` as the work progresses.

| Selection | What the report verifies |
|---|---|
| No selection, omit `--events` | Shows the intended comparison and checks the trend journal. |
| `--snapshot "$SNAPSHOT_SHA256"` | Replays the snapshot and checks the exact three-fund study window. Omitting evidence shows missing checks. |
| `--release "$RELEASE_SHA256"` | Replays the approved qualification and checks its dates, tickers and price provider. |
| `--registration "$REGISTRATION_SHA256"` | Also verifies the owner's archived registration and protocol against that release. Only this mode can show Ready. |

Append `--json` to get the same findings in machine-readable form. Exit 2 means the Treasury study is blocked for the selected inputs. Exit 0 means its input checks passed. Treat an error or missing output as a stop. Verify IDs, evidence and the snapshot cutoff. A verified snapshot ending too early shows the required close and actual cutoff as a blocker. Never substitute a shortened window. A Waiting step has no selected verified record. The tool does not search for alternative approvals or registrations.

- [Prepare one delivery](HISTORY_ACQUISITION.md), [check the independent records](EVIDENCE.md) and [investigate discrepancies](ACTION_RESOLUTION.md). Each fund card shows declared evidence spans and counts uncovered XNYS sessions after the opening close. Dividends run through the study close and splits through the price capture. Expand Selected records to check the qualification and evidence hashes when supplied. Full dates alone cannot establish correct payments or returns. Expand gaps and flags for affected dates. The return count refers to the independent check over the full window.
- [Review and approve a passing qualification](HISTORY_QUALIFICATION.md). [Register the study](MARKET_STUDY.md) only after reviewing the actual decision. Readiness never authorizes investment, checks live backup health, submits decisions or scores a portfolio.
- The trend status follows the private [registry](REGISTRY.md). An unreplayed frozen result stays hidden. A recorded stop stays archived. Keep the original release authority and replay environment for investigations.

The report contains private archive identifiers. It excludes owner statements, notes, raw prices and performance results.
