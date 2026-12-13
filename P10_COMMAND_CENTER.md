# P10 · Research command center

Use the command center to check the Treasury substitution study against one historical audit. The offline page shows the prices, open investigations, qualification, approval, registration and operational checks together. A daily delivery, an issuer notice and a registered study answer different questions. Each retains its own status.

## Prepare the inputs

Use a new private folder outside Git, with `umask 077` and `QL_HOME="$HOME/.quantlab"` exported. Use the same study window, May 30, 2007 through December 11, 2026, for every historical input.

1. Produce the [ten-fund audit](P9_AUDIT.md) using the paired Marilux snapshot and the three original EODHD receipts. Preserve the exact JSON bytes.
2. Run the [pilot refresh](P10_REFRESH.md) using the same Marilux and EODHD pilot snapshots. Its requested capture cutoff can be later than the study end. After a new capture, regenerate all dependent reports.
3. Run the [action review](P10_ACTIONS.md) with the same pilot snapshot and issuer directory. A secondary source can support a date without resolving it.
4. Reproduce the [price impact analysis](P10_IMPACT.md) against the original audit bytes. A partial comparison stays unavailable. Toggle price and adjusted views to distinguish the effect of distributions.
5. Optionally save a fresh [delivery verification](market/README.md#verify-delivery-from-the-pi) as `operations.json`. Use only a complete JSON report. An error with no report means the check is unavailable. Omit that argument and investigate the error. The page displays the observation time, flags and live or local scope. It does not poll the services.

## Export

```sh
uv run --locked --offline python -m quantlab.dashboard.command_center \
  --audit "$PRIVATE_DIR/audit.json" --refresh "$PRIVATE_DIR/refresh.json" \
  --actions "$PRIVATE_DIR/actions.json" --impact "$PRIVATE_DIR/impact.json" \
  --events "$ISSUERS" --operations "$PRIVATE_DIR/operations.json" \
  --out "$PRIVATE_DIR/command-center.html"
```

The new HTML file must be outside Git and the archive. It uses no external assets. Export can succeed while the study remains blocked. The default checks the snapshot from the audit. For a later stage choose exactly one of `--release ID`, `--registration ID` or `--study ID`. The last option replays an existing result and verifies its eight ledgers on the original revision. None of these exports register an experiment, approve a release or create a new study.

The page checks the report identities, dates, pilot receipts, coverage counts, disputed dates, original cash differences, revision comparisons and selected evidence against each other. It recomputes the selected study preflight from the archive. Diagnostic reports and delivery status are local inputs. Reproduce them from their sources to authenticate findings. Use the fingerprints in the page to identify which reports were displayed.

## Decision workflow

See [owner registration](MARKET_STUDY.md) for the release and statement requirements. A read-only preflight can run before approval. Replace `--snapshot` with `--release` or `--registration` and the corresponding ID as the study advances.

```sh
uv run --locked --offline python -m quantlab market-study check \
  --snapshot "$MARILUX_SHA256" --events "$ISSUERS"
```

Exit 2 means blocked. Exit 0 on a registration means the selected registration and release passed replay. The preflight never fills out owner statements, infers a decision or calculates portfolio performance. Inspect any remaining source discrepancies before deciding to proceed.

After the owner has approved the release, registered the study and chosen to run it, use a clean checkout in the original locked environment.

```sh
uv run --locked --offline python -m quantlab market-study execute \
  "$REGISTRATION_SHA256" --events "$ISSUERS"
uv run --locked --offline python -m quantlab market-study confirm \
  "$STUDY_SHA256" --events "$ISSUERS"
```

Use `pins.study` from a successful execution as `STUDY_SHA256`. Execution checks the full comparison before publication, then replays it from the archive. Confirmation only replays an existing receipt. Both require a clean recorded revision. If post-publication verification fails, preserve the receipt for investigation and withhold the decision.

The existing independent fixed-unit calculation checks each sleeve. The additional check compounds every net return from initial cash in all eight ledgers. It checks daily drawdown, trading amounts, turnover, fees and wealth before and after costs, then reconciles the final statistics. The preflight reads only the Treasury study. Confirmation checks the saved revision and the dashboard’s selected snapshot before replaying the ledgers. Relative tolerance is 1e−43 with a unit floor. It checks both decision gaps against the original primary summaries at full precision and applies the inclusive registered thresholds. A favorable result still requires separate owner review.
