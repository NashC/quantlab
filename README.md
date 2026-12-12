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
2. Run `register` below and save the registration UUID. Use the two 2007–2015 development exports described in the [data plan](DATA.md#collection-schedule), or prepare bounded copies if you already have full-history exports. Archive their original files in a private incoming directory and prepare its `bundle.toml` from the [bundle template](specs/marilux-bundle.example.toml). Verify both export settings, as-traded volume units and one issuer distribution per fund.
3. Run `develop` and follow the replay command in the report. Trace a switch using the ledger's earned and post-close weights, cutoff, fill prices and fees. Trace a distribution using the source rows and the bundle's recorded action evidence. After a successful replay, record your decision as `finish`, `fix` or `stop`.

```sh
uv run --locked --offline python -m quantlab register specs/trend-v1.toml --prior "$PRIOR_PATH"
uv run --locked --offline python -m quantlab develop --registration "$REGISTRATION_ID" --bundle "$BUNDLE_DIR"
uv run --locked --offline python -m quantlab replay --run "$RUN_ID" --snapshot "$SNAPSHOT_SHA256"
uv run --locked --offline python -m quantlab decide --run "$RUN_ID" --disposition finish --note "$OWNER_REASON"
```

The adapter accepts two grouped CSVs with a symbol column or two ZIPs with one SPY and one BIL CSV member each. It reads a session date or New York midnight timestamp from `time`, `date` or `datetime_et`, plus `open`, `high`, `low`, `close` and `volume`. For per-symbol ZIP members without a ticker column, names begin with `SPY_` or `BIL_`. Keep the originals and set aside any different layout until verified. The provider's grouped daily export layout, entitlement and settings still need an owner-side check on the actual files. [Marilux download format](https://marilux.dev/en/data?t=SPY)

The development evaluator accepts only the registered exploratory market window, with the documented allowance for early BIL rows in bounded downloads. It stops on missing, duplicate, invalid or out-of-span prices. The snapshot receipt records the source rows and expected and observed factors for the issuer action checks. When the download time is unknown, the receipt labels import time as an upper bound.

Each completed development run archives the exact bounded inputs, their hashes and the result. Replay requires the recorded commit, source fingerprint, lockfile, Python, uv and package versions. It rebuilds the ledger, metrics and report. An owner decision binds the matching replay ID and report hash. Commit the implementation before creating any run you want to restore from a clean checkout. `records` includes failed and interrupted attempts. The protected and prospective workflows are future roadmap items.

### If you already have full-history downloads

Register your dated prior before inspecting prices. Record any earlier acquisition and any outcomes you have already seen. Keep the original unadjusted and adjusted ZIPs in a private source directory with a completed `bundle.toml` that names them. Record the original download time if known. The preparation receipt distinguishes the original retrieval time from the local processing time.

```sh
uv run --locked --offline python -m quantlab prepare-development --registration "$REGISTRATION_ID" --source "$SOURCE_DIR"
uv run --locked --offline python -m quantlab develop --registration "$REGISTRATION_ID" --prepared "$PREPARATION_ID"
```

Save the preparation ID printed by the first command. The command filters each fund by its registered starting session and the December 31, 2015 cutoff. It validates the pair and archives the bounded copies with both original and selected hashes. Development and replay use the bounded copies.

To trace a price or distribution, match its source SHA-256 in the report artifacts to the CSV's `selected_sha256` in `selection.json`. The bounded data row number gives its position in `original_row_numbers`, counting from one and excluding the header. Check that original data row against the original CSV and its `original_sha256`. Keep the full downloads in private storage. Obtain the protected evaluation files separately after the freeze.
