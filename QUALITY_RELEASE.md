# US ETF quality release

This is a private, offline evidence package for the frozen 2011–2025 strategy grid.
A byte-for-byte match shows reproducibility only. No live trading or automatic promotion
is enabled. The full directory is retained even when a listing is quarantined.

## Rebuild

From the integrated research checkout, activate its locked Python environment and run

```sh
umask 077
export PYTHONPATH=src
python -B -m quantlab.quality_pipeline
```

The command stages a new private build and installs a hash-addressed release under
~/.quantlab/history/quality-releases. Existing keys are verified and never overwritten.
The source directories are ~/.quantlab and ~/Library/Application Support/QuantLab/Market.
Keep the underlying archived receipts, evidence, 2011/2016/2021 and one-year matrix
blobs, and the source database with its paired quality snapshot. A later vendor vintage
cannot substitute. The release stores their inventory and derived evidence, not a
second copy of the raw archive. Keep all outputs outside synced folders. The Mac
research backup covers ~/.quantlab. Confirm inclusion and restore separately.

For a completed staging directory and a trusted 64-character release digest use

```sh
python -B -m quantlab.quality_snapshot verify "$STAGED" "$KEY"
python -B -m quantlab.quality_snapshot install "$STAGED" "$KEY"
python -B -m quantlab.quality_snapshot verify "$HOME/.quantlab/history/quality-releases/$KEY" "$KEY"
```

Check the key against an independently retained copy. Hashes detect changes but
do not establish authenticity. Inspect dashboard.html offline. Filter a ticker,
review its evidence in qualification.sqlite, then consult registry.sqlite and
lifecycle.sqlite before changing any historical mapping. Preserve both versions.

## Evidence and grades

- Inventory records a SHA-256 digest, size, timestamp and relative path for each
  included file. It omits credentials, transient locks, hidden environment files,
  links, generated release directories and interpreter caches. File scans check
  changes during each read. Inventory is not a transactional snapshot of every
  writer or an inventory of the remote collector.
- Registry covers every listing in the frozen US ETF directory. A security or
  pending ID is not proof of uninterrupted identity. Historical mandate changes
  remain separate from present-day group assignments.
- The independent-source review compares only overlapping dates with available
  locally stored evidence. Different delivery channels may share an upstream feed.
  Check prices, dividends and split completeness independently. Missing observations
  never imply zero. Strict dividend differences include harmless rounding candidates.
- Lifecycle holds the five-year monthly universe, known notices, observed settlement
  evidence and an audit of prior selections. It cannot recover absent dead funds or
  prove contemporaneous membership. Earlier windows have less coverage.
- Quarantine takes priority for an identity or checked-field conflict. Bronze is
  inventory-level coverage with gaps. Silver requires matched price, dividend and
  split coverage over the full window and confirmed source independence. Gold also
  requires affirmative identity, membership, mandate and settlement proof. Raw
  receipts stay in the original archive. Continuous mandate and lifecycle attestations
  are unavailable for this checkpoint, so the release intentionally withholds Gold.
  A new evidence adapter and fresh review are required before issuing certificates.
- Reproduction always uses the unchanged original universe. Excluding all questionable
  histories ex post would introduce selection bias. The 28 strategy paths each
  restart in three windows. A run cannot pass with any uncertified target, assumed
  multiplier or incomplete historical universe. Results in replay.json and
  replay.sqlite remain diagnostic. No performance is published as certified.

## Review process

Start with selected quarantines, especially reused tickers and large close differences.
Resolve source semantics and precision before correcting any amounts. Preserve
original values and supporting receipts. Rebuild on a new key and compare changes
in eligibility, orders, settlements and wealth. Never edit a sealed package in place.

See SECURITY_REGISTRY.md, SOURCE_CROSSCHECK.md, LIFECYCLE_QUALIFICATION.md and
CONCENTRATION_STUDY.md for the scope and assumptions behind each table.

## Dated review (summary schema 2)

The strategy table retains the whole-history quarantine count. Use run_review
for distinct source differences by strategy and restart year. The overlap table
retains individual planned rebalance dates, so summing its rows can double-count
shared marks and repeated lookbacks. The dashboard's Dated review tab combines
the full paths, while Strategy checks separates each restart.

Selected active targets use the 253 closing levels ending at the signal date.
Passive benchmarks have no ranking window. Held prices include the actual fill
and final valuation close, including earlier announced sales. Actions exclude
the initial close of each interval. Unfilled targets have no holding exposure.
Dividend differences up to and including $0.0005 are labeled separately and
still count as conflicts. Off-calendar action evidence blocks a complete match.

Overlap measures exposure to a disagreement. It cannot identify the correct
source, prove a change in returns, or detect a different candidate displacing
a selected instrument. Missing comparisons remain unknown. Historical eligibility,
settlement evidence and mandate coverage remain separate certification gates.

The pipeline checks the destination before rebuilding. Use a physical private
directory outside source checkouts and cloud-sync folders. Preserve the printed
key separately and verify the installed copy against it. Temporary storage can
be purged even after a successful restore test.
