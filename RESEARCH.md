# Build a dataset and run a retrospective ETF study

Use `quantlab research` for fixed allocations with buy-and-hold or periodic rebalancing. This is a separate retrospective workflow for the [ten core ETFs](HISTORY_COVERAGE.md). The frozen weekly trend experiment and the [Treasury substitution protocol](MARKET_STUDY.md) retain their original release and registration requirements.

## Check a proposed study window

For a local DuckDB warehouse, [pin one complete reference per ETF](P13_WAREHOUSE.md) and substitute `--warehouse-pin "$work/pin.json"` for the explicit reference arguments below. This handles overlapping deliveries without joining observations from different snapshots.

Choose instruments, dates and [qualification profile](RESEARCH_POLICY.md) before inspecting results. Use one [prepared Marilux snapshot](HISTORY_ACQUISITION.md) with both reviewed ZIP completion times and [issuer evidence](HISTORY_EVENTS.md) for the cash and split ledgers. Use a different provider for raw close comparisons. Repeat `--reference` for disjoint EODHD captures. Keep input IDs, receipts and outputs private. No command here makes vendor requests.

Set the three input variables below to the private snapshot IDs and issuer folder. Use a fresh private working directory outside the checkout and cloud sync.

```sh
umask 077
export QL_HOME="$HOME/.quantlab"
WORK="$(mktemp -d "$HOME/quantlab-study.XXXXXXXX")"
research() { uv run --locked --offline python -m quantlab research "$@"; }
scope=(--snapshot "$MARILUX_SHA256" --reference "$EODHD_SHA256"
       --symbols SPY IEF BIL --start 2007-05-30 --through 2026-12-11
       --profile periodic --events "$ISSUERS")
research check "${scope[@]}" > "$WORK/check.json"
```

- `check` replays the original sources without writing to the archive or calculating portfolios. Exit 2 means blocked. Inspect `report.blockers`, `report.funds`, `report.warnings` and `report.sensitivity`. A missing report or other failure also stops publication.
- The opening raw close supplies the baseline. Every subsequent session needs independent terms. See [ex-date accounting and rounding checks](RESEARCH_ACTIONS.md). The check also validates the adjustment anchor, paired OHLC, session coverage, repeated histories, evidence identity and correction versions. Only fields needed for retrospective return research enter the panel. As-traded volume, cash availability on the payment date, contemporaneous publication and execution quality remain unverified.
- By default the issuer must cover the split window. Add `--reference-splits` to the scope only if an EODHD split record is suitable for the Marilux price history. This option accepts one unflagged split record covering every return interval with matching price sessions. It compares any overlapping issuer evidence and retains known split checks. It cannot combine partial periods. Review upstream independence before approval.
- An EODHD flag attributed to another ETF stays visible as a warning. A selected fund flag or unattributed receipt review blocks release. The comparison uses EODHD raw closes. Inspect each fund’s `reference_action_windows` for the original dividend and split spans and response hashes. Each endpoint is checked separately. An omitted payment inside a covered dividend period remains a conflict even if the split file is absent. Partial reference windows generate warnings. It never substitutes missing Marilux prices. A different provider alone cannot establish independent sourcing.
- `OPEN` and `CORRECTED` action decisions in scope block use of the original terms. A corrected scenario requires fresh verified inputs. Current decisions on either side are pinned. A changed head requires reassessment for new uses. Existing studies replay with their original decisions.
- `buy_and_hold` permits holding only. `periodic` also permits monthly, quarterly or annual rebalancing. Neither covers signal-driven strategies. Both apply the same action checks. The initial raw price and economic sensitivity limits are 1 and 0.5 bp respectively.

## Publish and verify

Only a passing check supplies `approval_template`. Review the sources, license, symbol continuity, corrections and warnings. Copy that object to a new private `approval.json`. The owner sets `decision` to `approve`, records the actual UTC decision time in `recorded_at_utc` and explains the evidence and permission for personal use in `evidence_and_rights_review`. Keep the exact qualification hash.

```sh
research build "${scope[@]}" --approval "$WORK/approval.json" > "$WORK/release.json"
```

Use `dataset_sha256` from that receipt as `DATASET`. Build rechecks all inputs, then stores the approved report, issuer manifest and documents, reference rows, reconstructed panel and owner decision by hash. The original price snapshots must remain in the private archive. Verification reconstructs the report from the archived inputs without needing the working folder.

```sh
research verify "$DATASET" > "$WORK/verified.json"
research export "$DATASET" --out "$WORK/panel.parquet" \
  --market-python "$HOME/Library/Application Support/QuantLab/MarketTools/venv/bin/python"
```

Export is optional. Use the Python interpreter from the [market environment](market/README.md) with DuckDB. The owner-only output includes dataset ID, symbol, date, close, vendor adjusted close, cash, split, total return and total index. All columns use strings to preserve decimal precision and ISO dates. The opening cash, split and return are null. The worker reads back every value before exclusive publication. For analytical SQL, cast the date and desired values explicitly. The research runner reads the verified archive directly.

## Register and run

Use the [example JSON configuration](RESEARCH_ENGINE.md) as `config.json` or adapt it to your question. The config controls benchmark, portfolios, cash, fees, slippage, rolling horizon and stress windows. Use the same checkout, locked interpreter and environment throughout registration, execution and replay. Prefer a clean revision for recoverability.

```sh
research template "$DATASET" --config "$WORK/config.json" > "$WORK/plan.json"
```

The owner records the question, prior and previous trials in `research_question` and `prior_and_previous_trials`, sets `decision` to `register` and enters the actual UTC decision time in `recorded_at_utc`. Registration binds the complete plan, dataset, source code fingerprint and environment. Use `registration_sha256` from the receipt as `REGISTRATION`, then `study_sha256` as `STUDY`.

```sh
research register --plan "$WORK/plan.json" > "$WORK/registration.json"
research run "$REGISTRATION" > "$WORK/result.json"
research replay "$STUDY" > "$WORK/replay.json"
cmp "$WORK/result.json" "$WORK/replay.json"
research replay "$STUDY" --ledger primary/hold > "$WORK/hold.json"
```

Every run scores both price paths with the same approved actions and mandate. Review the signed primary-minus-reference gaps in cumulative return, CAGR, volatility, maximum drawdown and excess return. The `worst_sessions` fields retain the earliest largest absolute difference for daily net return, drawdown and portfolio wealth. Wealth differences are measured in basis points of starting cash. Dates are null for identical paths. A gap above the profile limit on any of these tests, a change in ranking against the benchmark or a trade changing side, including to or from zero, produces `REVIEW` and exit 2. Preserve the result for investigation. A successful replay verifies the exact receipt and both sets of ledgers. Use `reference/hold` to inspect the other path. A ledger export verifies the complete study first.

The archive uses `history/research/<sha256>` for receipts and `history/objects/<sha256>` for evidence and data. Include the updated [backup helper](collector/backup/README.md) when deploying the new receipt protection. Its version 3 inventory refreshes earlier cached backups and protects final study receipts as well as the objects they reference. Keep private originals, the checkout and its locked environment available for recovery.
