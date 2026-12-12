# QuantLab

QuantLab runs a local exploratory comparison of a weekly SPY/BIL trend rule against buy-and-hold SPY and a buy-and-hold 80/20 SPY/BIL portfolio. [Design](DESIGN.md) · [Roadmap](ROADMAP.md) · [Protocol](PROTOCOL.md)

## Run the synthetic accounting check

Use Python 3.13.5 and uv from a Git checkout. Set the environment and archive outside the checkout. A first sync can download the locked packages. The commands after sync run offline.

```sh
export UV_PROJECT_ENVIRONMENT="${TMPDIR:-/tmp}/quantlab-venv"
export QL_HOME="$(mktemp -d "${TMPDIR:-/tmp}/quantlab-fixture.XXXXXX")"
uv sync --locked
uv run --locked --offline python -m unittest discover -s tests -v
uv run --locked --offline python -m quantlab fixture
uv run --locked --offline python -m quantlab records
```

The report prints its replay command. The fixture uses invented prices and preassigned targets to isolate mark-before-trade accounting, a distribution, a reverse split and both switch fees. The acceptance tests also exercise the actual 200-session signal with invented prices on the development calendar.

## Run development privately

1. Use a separate personal account or storage unmounted from assistant sessions. Set `QL_HOME` to a private local archive outside the checkout. Copy and complete the [owner prior](specs/owner-prior.example.toml) before opening prices. Set `status = "owner_recorded"` after recording your own prior, decision, previous trials and basis for personal data access.
2. Run `register` below and save the registration UUID. Obtain only the two 2007–2015 development exports described in the [data plan](DATA.md#collection-schedule). Archive their original files in a private incoming directory and prepare its `bundle.toml` from the [bundle template](specs/marilux-bundle.example.toml). Verify both export settings, as-traded volume units and one issuer distribution per fund.
3. Run `develop` and follow the replay command in the report. Trace a switch using the ledger's earned and post-close weights, cutoff, fill prices and fees. Trace a distribution using the source rows and the bundle's recorded action evidence. After a successful replay, record your decision as `finish`, `fix` or `stop`.

```sh
uv run --locked --offline python -m quantlab register specs/trend-v1.toml --prior "$PRIOR_PATH"
uv run --locked --offline python -m quantlab develop --registration "$REGISTRATION_ID" --bundle "$BUNDLE_DIR"
uv run --locked --offline python -m quantlab replay --run "$RUN_ID" --snapshot "$SNAPSHOT_SHA256"
uv run --locked --offline python -m quantlab decide --run "$RUN_ID" --disposition finish --note "$OWNER_REASON"
```

The adapter accepts two grouped CSVs with a symbol column or two ZIPs with one SPY and one BIL CSV member each. It reads `date` or midnight `datetime_et`, plus `open`, `high`, `low`, `close` and `volume`. For per-symbol ZIP members without a ticker column, names begin with `SPY_` or `BIL_`. Keep the originals and quarantine any different layout until verified. The provider's grouped daily export layout, entitlement and settings still need an owner-side check on the actual files. [Marilux export documentation](https://marilux.dev/en/docs/flatfiles)

The CLI accepts only the registered exploratory market window. It stops on missing, duplicate, invalid or out-of-span prices. The snapshot receipt records the source rows and expected and observed factors for the issuer action checks. When the download time is unknown, the receipt labels import time as an upper bound.

Each completed run archives the original inputs, their hashes and the result. Replay requires the recorded commit, source fingerprint, lockfile, Python, uv and package versions. It rebuilds the ledger, metrics and report. An owner decision binds the matching replay ID and report hash. Commit the implementation before creating any run you want to restore from a clean checkout. `records` includes failed and interrupted attempts. The protected and prospective workflows are future roadmap items.
