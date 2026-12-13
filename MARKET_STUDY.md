# Register and replay the Treasury substitution study

The [proposed protocol](PORTFOLIO_STUDY.md) covers the four fixed buy-and-hold portfolios and two entry fees. Preview the [offline dashboard](STUDY_DASHBOARD.md) on invented prices with `market-study demo`. The draft and the demo are available before any data approval.

## Prepare the private record

Use the original checkout with its locked Python environment. Set `PRIVATE_DIR` to a private working directory outside the checkout and `EVENTS_DIR` to the independent evidence directory. Choose a fresh filename for the draft.

```sh
umask 077
export QL_HOME="$HOME/.quantlab"
uv run --locked --offline python -m quantlab market-study template > "$PRIVATE_DIR/owner.json"
```

Review the generated weights, dates, assumptions, thresholds and the written protocol. The template pins the protocol with a SHA-256 hash. Changes to these terms require a revised protocol and fresh template. The private owner fields are free text.

| Field | Owner statement |
|---|---|
| `owner_prior` | What do you expect IEF to contribute and what would change your mind? |
| `decision_this_could_change` | Which research decision could the result change? |
| `prior_knowledge_and_trials` | What SPY, BIL or IEF results, prior tests or historical episodes have you seen? |
| `personal_data_access_basis` | What permission supports this private study and retention of its inputs? |

[Qualify and approve the data](HISTORY_QUALIFICATION.md#qualify-a-study-window) separately. Use one paired Marilux release spanning May 30, 2007 through December 11, 2026 with SPY, IEF and BIL. Check the [corporate-action findings](ACTION_REVIEW.md) and any outstanding provider differences. A successful data check alone leaves the study unregistered.

## Register the decision

After approval, put the full release ID into `release_sha256`. Enter the actual time of your decision as an ISO 8601 UTC timestamp ending in `Z` in `recorded_at_utc`. Set `decision` to `register` when you have reviewed the record. The owner uses the private OS account to file the decision.

The private archive retains the exact owner file and protocol document. Retrying with identical bytes verifies the original receipt and preserves its ID and filing time, even for concurrent submissions. A changed file creates a distinct registration. The command reports both the owner's decision time and the archive filing time while keeping the four statements private.

```sh
uv run --locked --offline python -m quantlab market-study register "$PRIVATE_DIR/owner.json" --events "$EVENTS_DIR"
uv run --locked --offline python -m quantlab market-study verify-registration "$REGISTRATION_SHA256" --events "$EVENTS_DIR"
```

Use the full printed `registration_sha256` for `REGISTRATION_SHA256`. Verification rebuilds the registration, rechecks the archived approval, original snapshot and evidence, and confirms that the exact study dates and required funds are covered. The archived trend experiment has its own registration and decision process.

## Crisis replay

The [crisis replay](src/quantlab/crisis_replay.py) follows the four portfolios through the financial crisis, COVID-19 selloff and calendar 2022 using the exact dates in the registered protocol. It carries forward the positions held at the opening close. Each ETF contributes its change in value divided by portfolio wealth at that close. The contributions sum to the window return. Entry fees have already reduced invested wealth.

The worst decline starts and bottoms inside the window. Its ETF breakdown measures signed gains from that portfolio’s peak to its trough, divided by peak wealth. These contributions sum to the negative of the loss magnitude. A gain offsets losses in other holdings. Different portfolios can have different peaks and troughs. Compare full-window returns for a common set of dates.

Recovery is the first subsequent close back at that peak, possibly after the event ends. A later loss cannot move the event trough. An open recovery measures elapsed time through the study cutoff. Missing endpoints make a window unavailable. Interior missing sessions invalidate the study. Every reported position is checked against the entry allocation, adjusted prices and available cash through the recovery cutoff.

The study receipt contains `crisis_replay` under both fee settings. The dashboard shows the primary 5 bp results. This descriptive view leaves the decision criteria unchanged. The synthetic demo uses up to the first 63 invented returns and never labels them as historical crises.

## Execute and verify

For a combined preflight, checked run and archived replay, use the [P10 decision workflow](P10_COMMAND_CENTER.md#decision-workflow). The individual commands below remain available for replay and export.

```sh
uv run --locked --offline python -m quantlab market-study run "$REGISTRATION_SHA256" --events "$EVENTS_DIR"
uv run --locked --offline python -m quantlab market-study replay "$STUDY_SHA256" --events "$EVENTS_DIR"
uv run --locked --offline python -m quantlab market-study replay "$STUDY_SHA256" --events "$EVENTS_DIR" \
  --ledger candidate --fee 5 > "$PRIVATE_DIR/candidate-5.json"
```

Run returns the `study_sha256` to use as `STUDY_SHA256`. Each original CSV member and data row remains traceable, including exports in ZIP files. The independent calculation derives fixed adjusted units from entry cash and verifies every session, sleeve, fee, drawdown and portfolio summary at higher decimal precision. The runner archives all eight ledgers and the dashboard, then publishes the study receipt. A repeated run with identical inputs and environment returns the same ID.

Replay checks the code revision, environment, protocol and release before calculating portfolios. It regenerates all artifacts and compares their exact bytes and receipt before emitting the summary or a requested export. A retry of an identical run fails if an archived ledger is missing. Recover damaged files from a verified backup.

Choose `candidate`, `passive`, `defensive` or `equity` and a fee of `5` (default) or `15`. Use [the dashboard export](STUDY_DASHBOARD.md) for the full decision view. If verification fails, treat the study as blocked and inspect the reported input or environment difference. Preserve the private archive, independent evidence folder, original checkout and recorded environment for replay.
