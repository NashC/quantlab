# Archive backtests

From a clean research checkout, run `.venv/bin/python -IB -m quantlab explore studio --open-browser` and choose **Archive backtests**. The studio is local. It uses the Historian and its matching verified quality evidence. For offline work, append `--bundle "$PIN"` with the path to an existing private pin. For a Data handoff also provide its independent manifest digest via `--handoff-sha256`.

1. Choose full calendar years from 2011 through 2025. **Check history** includes the warm-up needed for 252 returns through the close before entry. The worker checks one date range at a time. The first scan can take a long time. Keep the studio running. Rechecking the same dates reconnects to an active check.
2. Review exclusion reasons and warnings. A fund must have an unambiguous US ETF identity, a supported venue, USD quotes, an exact usable calendar and reconcilable prices and actions. An empty action response from one provider remains limited evidence. Readiness applies only to this source and interval. A pin covers only the listings it contains.
3. Select eligible funds. **Select all eligible** includes funds outside the current filter. Choose 2–10,000 symbols. Set top funds to zero for equal weighting or choose a smaller count for ranked selection. BIL participates like any selected ETF. There is no equity cap or cash reserve in this workflow.
4. Run the backtest. At each month or quarter start, use 63, 126 or 252 observations through the prior close. Momentum ranks cumulative log growth highest first. Low volatility favors the smallest sample standard deviation of daily simple returns. Risk-adjusted ranking favors the highest arithmetic mean divided by that deviation and stops on zero volatility when ranking is required. Score ties at 12 decimal places break in ticker order. The strategy and equal reset fill at the first session close. Equal hold trades at inception only. Each account starts with $10,000, pays on both purchases and sales and ends without liquidation. Turnover sums traded value divided by pre-trade wealth at each fill.
5. Save the result ID. **Replay result** checks the original matrix and recomputes the receipt on a clean revision. A newer revision can replay an old run only if the entire original receipt reproduces exactly. New runs require fresh qualification on the current revision. Keep the private studio root, including `archive-matrices`, `archive-runs` and `archive-batches`. An ID alone cannot restore missing files.

The private cache stores little-endian daily simple returns by column with a content checksum. Source identity, calendar, code and environment bind the manifest. A new qualification verifies the input source even on cache hits. A run uses its frozen matrix. On a snapshot mismatch, use an earlier verified pin or wait for Data to publish matching evidence. Never combine mismatched snapshots.

## Comparing periods

Add trailing periods before checking history. Review each period’s eligible and blocked counts. Select funds eligible in every period to replace your selection with the intersection, or choose a common subset manually. Different checkpoints or ineligible selections prevent freezing. Overlapping periods share observations.

A positive dollar threshold screens the previous 63 sessions’ mean raw closing price times shares traded at each rebalance. Zero disables the screen. The equal reset control follows the screen and equal hold keeps its initial positions. A trial stops if fewer than two funds or fewer than the requested count remain.

Choose a positive top count to compare all three rankings. Save the batch ID. Pause between trials or resume by ID after restarting. Completed results replay, failures stay visible and unfinished trials require the original revision. To change a failed plan, freeze a new comparison.

This is retrospective fixed-universe research. Requiring a complete history can favor survivors and exclude new listings. The engine does not reconstruct historical membership or qualify international securities. A 1,000-fund synthetic run tests capacity only. Count real eligible ETFs separately.

## Review a frozen scan

Open **Why funds were excluded** after checking history. The list ranks reported causes by affected ticker count. A ticker can occur in several groups. The initial directory check stops at the first failed gate. Later checks retain up to five reasons and flag truncated evidence. A single reported cause does not guarantee that a fix would qualify a fund.

For private examples and the exact tickers that gained or lost eligibility, copy the hashes from **Matrix identity** and run this from the research checkout with its Python environment active.

```sh
PYTHONPATH=src python -B -m quantlab.archive_review "$STUDIO_ROOT/archive-matrices" "$CURRENT" --baseline "$PRIOR"
```

Omit the baseline to inspect one matrix. Append `--include-codes` to list all affected tickers per cause, including every fund short by one price row. The comparison verifies both manifests and return files and requires the same source, window, calendar and listings. It reads existing files only. Reverse the hashes to inspect the opposite transition. Keep the original inputs for replay and the report private. Counts reflect reported reasons. Verify root causes independently.

## Rehearse engine capacity

Run `PYTHONPATH=src python -B scripts/archive_rehearsal.py` for a seeded 1,000-column synthetic 2021–2025 run. It times the engine after input construction and checks passive controls across equal weighting and monthly top-20 momentum. The separate reference test reconciles daily wealth and costs with a share ledger on a small synthetic panel.
