# Historical ETF snapshots

[Coverage targets](HISTORY_COVERAGE.md) · [Source selection and rights](HISTORICAL_PROVIDERS.md) · [Roadmap](ROADMAP.md)

Use this offline path to inspect a private download before considering a market study. It makes no API requests. The [portfolio comparison](PORTFOLIO.md) still requires synthetic inputs. The importer has no path to the experiment journal, evaluator, market warehouse or dashboard pins.

## Capture and replay

Use a private `QL_HOME` outside all checkouts and synced folders. Choose the last completed XNYS session you meant to collect. A stale export should show a trailing gap. Do not move the cutoff back to hide one.

```sh
export QL_HOME="$HOME/.quantlab"
uv run --locked --offline python -m quantlab history import \
  --marilux "$EXPORT_DIR" --issuer "$ISSUER_DIR" --through 2026-12-11
uv run --locked --offline python -m quantlab history list
uv run --locked --offline python -m quantlab history verify "$SNAPSHOT_SHA256"
```

Use the full ID printed by import or list. Import and verify print a private JSON report. Success means the command completed. Check `status` before interpreting the result. List checks the manifest identity. Verify also hashes every input and normalized object, reruns parsing, session coverage and event reconciliation, and compares canonical bytes. Keep the checkout revision and locked environment available for replay. A later change to a check can require the original revision.

Each capture has its own UTC observation time and SHA-256 manifest in `$QL_HOME/history/snapshots`. Byte-identical objects are shared under `history/objects`. The normalized hash identifies the panel independently of the observation time. A locked writer syncs the objects before publishing the manifest exclusively. An interruption can leave unused objects. Retrying never replaces a prior capture. Store the snapshot ID separately for independent verification. Local hashes alone do not authenticate a source. Keep these files private and include them in encrypted backups.

## Input contracts

**Marilux** accepts a folder with a `bundle.toml` and two named original exports. Repeat `--marilux` for disjoint groups of ETFs from the same collection. Keep different vintages separate. Use ZIPs containing one CSV per ticker or grouped CSVs with a ticker column. Use the actual download settings and dated terms reference. This example assumes you verified the raw units. If retrieval time is unknown, omit it and the import time will serve as an upper bound.

```toml
raw_file = "unadjusted.zip"
adjusted_file = "adjusted.zip"
source_url = "https://marilux.dev/en/data"
terms_reference = "https://marilux.dev/en/terms reviewed 2026-12-12"
[settings]
provider = "Marilux"
frequency = "daily"
session = "regular"
timezone = "America/New_York"
currency = "USD"
volume_basis = "as_traded_shares"
raw_adjustment = "unadjusted"
adjusted_adjustment = "splits_and_dividends"
```

The optional `--issuer` folder supports the existing State Street SPY/BIL evidence format. It contains [distributions.xlsx](https://www.ssga.com/library-content/products/fund-data/etfs/us/spdr-etf-historical-distributions.xlsx), [split.pdf](https://www.ssga.com/library-content/products/fund-docs/etfs/us/tax-documents/SPDR-Bloomberg-Barclays-1-3-Month-T-Bill-ETF-2017-Form-8937.pdf) and `receipts.json` with a `source_sha256` mapping from both filenames to reviewed hashes. The adapter checks those hashes, reads the first distribution sheet, sums dividends and both capital-gain columns on each ex-date, and omits zero cash. It uses the previously reviewed BIL one-for-two reverse split on 2017-11-30 and checks paired volume units. It does not extract terms from a new PDF. Reconfirm that schedule and workbook currency before extending this evidence. Other Marilux funds remain unverified for actions.

**EODHD** takes one completed local receipt folder using the [collector format](collector/README.md). Keep credentials and request URLs with tokens out of all inputs.

```sh
uv run --locked --offline python -m quantlab history import \
  --eodhd "$RECEIPT_DIR" --through 2026-12-11
```

Supply `receipt.json` with `source` EODHD, `status` collected or review, `flags` and `files` keyed by response filename. Each entry needs SHA-256 in `sha256`, UTC `received`, `rows`, and ISO dates `first` and `through`. The response files are original arrays named like `SPY-eod.json`, `SPY-div.json`, `SPY-splits.json`. This adapter checks the individual receipt and retains review flags. It cannot verify the collector chain, quota journal or retrieval rights. Use the existing collector verifier for those checks.

Use raw OHLC, adjusted close, reported post-split volume, USD `unadjustedValue` at the ex-date and new/old split terms. The volume is preserved in provider units. [Conversion and independent reconciliation](DATA.md#when-to-change-feeds) are still required before liquidity analysis. Both action responses must cover the bar request. Missing evidence is `UNVERIFIED`. Explicit empty arrays mean the provider reported no events in that interval.

## Reading the checks

- Each fund has a [session audit](HISTORY_COVERAGE.md) and a separate validation result. The common count intersects observed trading dates across **all ten**. A partial collection can have useful individual histories and zero common dates. No filling, splicing, rebasing or proxy substitution occurs.
- For each adjacent regular session, let `P` be raw close, `A` adjusted close, `s` new shares per old share and `D` cash per new share. Compare `A₁/A₀` with `s × (P₁ + D) / P₀`. Flag an absolute difference above 0.0001 as `return_gap`.
- A backward adjustment can discount the previous close by cash. Compare `(A₀/P₀)/(A₁/P₁)` with `1/s − D/P₀`. Flag a relative difference above 0.0001 as `factor_gap`. A return gap alone can reflect the convention. Review both checks before attributing an error.
- Missing or unexpected sessions, actions without a usable pair, nonpositive implied factors, no adjacent returns and absolute reconstructed moves of at least 30% also need review. Structural failures such as duplicate bars, mismatched raw/adjusted dates or invalid prices abort import. No automatic repairs.
- `PASS` describes these checks only. It cannot establish that all actions were supplied, that historical values were available at the time or that a fund is ready for a new study. Confirm independent sources, unresolved discrepancies, eligibility and the research decision separately.
