# Assess one ETF at a time

`etf-qualification` replays the private snapshots for a fixed XNYS window and reports which funds have passed the automated checks. A failure in one fund does not disqualify an unrelated fund. Shared capture problems, copied series and unresolved action decisions can affect multiple funds.

## Run offline

Use immutable IDs from [the history archive](HISTORY.md). Choose the dates before checking the outcome. The opening close supplies the baseline for returns.

```sh
umask 077
export QL_HOME="$HOME/.quantlab"
uv run --locked --offline python -m quantlab etf-qualification \
  --snapshot "$PAIRED_MARILUX" --reference "$EODHD_PILOT" \
  --symbols SPY BIL --events "$ISSUER_EVIDENCE" \
  --start 2007-05-30 --through 2026-12-11 > "$PRIVATE_DIR/core.json"
```

Repeat `--snapshot` for disjoint candidate captures and `--reference` for disjoint captures from a second provider. One capture may contain several funds. The default selection covers every ETF present on the candidate side. An explicit selection must be available, and every supplied capture must contribute a selected fund. Each cutoff must cover the requested final close. The tool never stitches different vintages or shortens a window.

For the sector and industry archive, run a separate check. Supply the original State Street US distribution workbook to include its cash comparison.

```sh
uv run --locked --offline python -m quantlab etf-qualification \
  --snapshot "$XHB_CAPTURE" --snapshot "$XSW_CAPTURE" \
  --state-street "$ISSUER_EVIDENCE/distributions.xlsx" \
  --start 2019-11-11 --through 2026-12-11 > "$PRIVATE_DIR/industries.json"
```

## Read the decisions

- `funds[SYMBOL].status` is the individual decision. `passing` lists every passing ETF, including when another is blocked. Exit 0 requires all requested funds to pass. Exit 2 accompanies a valid report with blockers. Treat a missing report or other error as a stop.
- `coverage` checks every expected session and counts adjacent returns without crossing missing observations. A coverage pass establishes only the calendar check.
- For core ETFs, `qualification_status` preserves the individual result from [history qualify](HISTORY_QUALIFICATION.md). The new decision also requires a clean capture, independent action and share-unit checks under that protocol, and exact raw-close agreement across providers for the full window. `close_comparison` includes counts, example differences and hashes. A missing reference blocks the fund. Matching vendor prices cannot establish independent sourcing or the official listing close. Review [external price evidence](P9_PRICE_EVIDENCE.md) and any conflicts separately.
- For schema 3 histories, `ARCHIVE_ONLY` remains a blocker. The workbook screen lists positive distribution dates with a missing counterpart, an explicit zero against positive cash, or a difference above $0.0005 per share. A missing row appears as null. This screen cannot establish complete cash or split ledgers. Native flags remain visible even when a pricing convention fits.
- The command discovers the current correction versions for selected candidate and reference captures and replays their evidence. Repeat `--correction SHA` to require particular current versions. A stale, unrelated or duplicate pin fails the run. Omitting the option still checks the current versions. Cash decisions affect dates after the opening close through the final close. Split decisions extend through the relevant capture cutoff because subsequent splits affect volume units. `OPEN` and `CORRECTED` block use of the original inputs. A `CONFIRMED` decision leaves every other check in force.

Keep the report, evidence, code revision and lockfile together privately. The report records capture IDs, normalized hashes, correction IDs and applicable evidence hashes. To reproduce a core `qualification_sha256`, run `history qualify` for that capture with its exact listed symbols, evidence and dates. Recheck after any new capture or correction.

An individual pass identifies a candidate for owner review. This command always sets `research_authorized` to false. It never changes a price, creates a combined panel, approves a [dataset release](HISTORY_QUALIFICATION.md#approve-and-replay-a-dataset-release), or changes study membership.

## Supplement missing raw close comparisons

Core candidates can use `--inventory "$MARILUX_INVENTORY"` to check staged raw bars and `--gld-workbook "$GLD_FILE" --gld-sha256 "$GLD_SHA256"` to check sponsor prices. Supply both GLD arguments together. A full reference capture takes precedence over inventory rows. Select either a GLD reference capture or the sponsor workbook. Each fund uses a single comparison series throughout the window.

Rejected inventory bars and nonpositive sponsor prices or volumes contribute no closes. Missing dates stay visible. Staged and sponsor checks always leave a blocker, even if every usable price agrees. Exact comparisons include small differences in decimal precision. Use [bar diagnostics and the signed price review](CLOSE_EVIDENCE.md) to assess their size and direction.
