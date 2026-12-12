# QuantLab

Sprint 0 defines the SPY/BIL experiment, shared Python types and a hand-calculated reference bundle. The research specification is a draft until the owner records a prior. [Design](DESIGN.md) · [Roadmap](ROADMAP.md) · [Protocol](PROTOCOL.md)

## Verify the kickoff

Use Python 3.13.5 and uv. Set `UV_PROJECT_ENVIRONMENT` to a local directory outside Dropbox. A first sync can download the locked packages. The checks use only committed synthetic inputs.

```sh
export UV_PROJECT_ENVIRONMENT="${TMPDIR:-/tmp}/quantlab-venv"
uv sync --locked
uv run --locked --offline python -m quantlab --version
uv run --locked --offline python -m unittest discover -s tests -v
```

The CLI exposes help and version in Sprint 0. Registration, fixture evaluation, reporting and replay are Sprint 1 work.

## Handoff to Sprint 1

- **Data** returns a `ValidatedDataset` sorted by session then symbol, plus the scheduled `DecisionSession` values using the pinned exchange calendar. Validate keys, chronology, provenance, price and volume units before the handoff. Keep the original files and full manifest private.
- **Quant** takes the validated dataset, the explicit decision schedule and immutable `EvaluationSettings`. Return an `EvaluationResult`. Close-to-close returns accrue to the previous positions. Fees apply after marking, so the new holding first earns a return on the next session.
- **Integration** loads [the draft](specs/trend-v1.toml), creates the run record, calls the other components, propagates lineage and renders the result. The protocol defines the CLI and extended receipts. Failure records preserve the reason and omit performance.
- **Verification** uses [the hand case](tests/fixtures/README.md) as an independent reference. The supplied close-time schedule isolates accounting from the moving-average calculation. Add strategy and calendar checks before integrating data.

All timestamps crossing the interface are timezone-aware UTC. Session dates follow New York market dates. Prices and money are decimal values. Weights and return metrics are fractions. Fees in configuration are basis points per leg. Keys use provider file SHA-256 and one-based CSV data-row numbers, excluding the header. Historical availability uses the scheduled cutoff as a modeled assumption. Paper availability uses the actual receipt and commitment times.

## Owner input

Copy [the prior template](specs/owner-prior.example.toml) to a private directory and fill in your own prior and the decision it could change before registration. Use personal storage outside the checkout for `QL_HOME`, and keep licensed observations outside development sessions. The next real-data step uses only the development-window exports in the [data plan](DATA.md#collection-schedule).
