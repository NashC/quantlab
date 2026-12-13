# Fixed-weight portfolio simulation

Use `quantlab.portfolio.simulate_portfolio` to compare an initial allocation left to drift with the same allocation reset on a calendar schedule. This exploratory API accepts **synthetic** `ValidatedDataset` inputs only. It reads no archive, generates no signals and makes no experiment decisions. Market observations remain ineligible until separately qualified.

## Interactive comparison

Run `uv run --locked --offline python -m quantlab dashboard --portfolio`. Optionally add `--out /path/to/new.html` to keep a named copy. The self-contained HTML includes the synthetic price panel, snapshot hash and sample moments. The command cannot combine this view with a saved run, registry or linked export.

1. Start with 60% SPY and 40% BIL reset quarterly against all ten assets held from equal starting weights. **Copy A to B** then change just one schedule to isolate the effects of rebalancing. Alternatively, choose a preset or edit any weight. Weights are percentages with up to two decimal places. Both columns must total 100%. If possible, the page offers a button to assign the residual to BIL. No weights change automatically. An invalid A cannot overwrite B.
2. Set a common cost from 0 to 100 basis points per purchase or sale. Both simulations start with $10,000. Choose wealth, drawdown, cumulative turnover or cumulative fees. Drag, tap or use the session slider and arrow keys to inspect one close. The summary always covers the full period. **Drawdown** links to the latest peak before the first deepest loss, the trough and the first recovery. The peak can be initial cash and recovery can remain open. **Turnover** and **Fees** show steps at trading closes. Use **Previous trade** and **Next trade** to inspect actual activity in either portfolio, including entry.
3. Select a [risk sample](DIVERSIFICATION.md#inputs-and-interpretation) to see correlations, daily volatility, diversification ratios and signed variance contributions. Stress uses the prior SPY close and a 10% threshold. The trailing estimate covers the last 63 returns. Compare the target fraction of capital with the share of total variance for each ETF. This panel assumes fixed target weights before fees, so changing a schedule or trading cost leaves it unchanged. If cancellation leaves variance within floating-point uncertainty, the page withholds the ratio and shares.
4. **Export CSV** writes all sessions for A and then B, with the scenario hash, settings and target weights on every row. Each row includes the action, pretrade wealth, absolute dollars traded, session fees and session turnover. A scheduled reset can have zero trades. Cumulative fees and turnover include entry. Drawdown is a positive loss fraction. Turnover and weights are fractions. Reloading discards edits.

All 753 closes from January 2022 through December 2024 follow an invented scenario on the XNYS calendar. A seeded generator combines two shared shocks with individual variation and a period of decline and recovery. ETF labels identify the inputs. The values carry no evidence about those funds. The page uses JavaScript floating-point arithmetic and solves the post-fee balance by bisection. The [checks](tests/dashboard-portfolio.test.cjs) compare every close under each schedule to the Decimal engine and recalculate correlations and risk contributions directly from returns. [Browser tests](tests/browser/README.md) independently reconstruct exported paths for buy-and-hold, single-asset and monthly two-asset cases.

## Save and replay a synthetic comparison

Use the content-addressed runner to compare fixed-weight allocations and keep the exact settings. The built-in scenario is the same 753-close invented panel used by the dashboard. The dataset command prints the full snapshot hash, calendar, dates and fixed seed. It needs no archive.

```sh
uv run --locked --offline python -m quantlab portfolio-study dataset
```

Copy the printed snapshot hash into a local TOML file. Use actual TOML dates and numeric values. Each portfolio can choose its own schedule. The evaluation dates, initial capital and fee rate apply to every portfolio.

```toml
schema_version = 1
study = "passive-comparison"
dataset = "synthetic-portfolio-v1"
snapshot_sha256 = "REPLACE_WITH_THE_FULL_SNAPSHOT_SHA256"
first_session = 2022-01-03
last_session = 2024-12-31
starting_cash_usd = 10000
fee_basis_points_per_leg = 5

[portfolios.diversified]
label = "60% SPY / 20% IEF / 20% BIL"
rebalance = "buy_and_hold"
weights = {SPY = 0.6, IEF = 0.2, BIL = 0.2}

[portfolios.spy]
label = "SPY"
rebalance = "buy_and_hold"
weights = {SPY = 1}

[portfolios.passive]
label = "80% SPY / 20% BIL"
rebalance = "buy_and_hold"
weights = {SPY = 0.8, BIL = 0.2}
```

```sh
export QL_HOME="$HOME/.quantlab"
uv run --locked --offline python -m quantlab portfolio-study run "$SPEC_TOML"
uv run --locked --offline python -m quantlab portfolio-study replay "$STUDY_SHA256"
```

Set `SPEC_TOML` to the file path and use the full `study_sha256` printed by run for `STUDY_SHA256`. The receipt lives at `$QL_HOME/portfolio-studies/<study_sha256>.json`. It contains the exact TOML and hash, source and snapshot hashes, assumptions, code and lockfile hashes, summary results and a ledger hash for each portfolio. Both commands print the same identity and summary. A repeat run reuses the identical receipt, and replay recalculates every session and checks the exact saved bytes. Replay rebuilds each ledger. To obtain the exact JSON bytes covered by the ledger hash, use a portfolio table identifier, such as `passive` in the example, with `portfolio-study replay "$STUDY_SHA256" --ledger passive`. The command emits these bytes only after complete replay succeeds. Keep the original checkout and locked environment for replay after changes to code or dependencies.

The runner accepts only its built-in invented scenario. A market-data study requires a registered protocol and a future entry point that verifies an approved historical dataset release and its exact coverage before passing those prices to the engine.

## Try the accounting case

Run from the repository root in the locked research environment.

```python
from decimal import Decimal
from pathlib import Path

from quantlab.fixture import load_fixture
from quantlab.portfolio import Rebalance, simulate_portfolio

files = Path("tests/fixtures").glob("accounting-*")
dataset, schedule, settings, _ = load_fixture({p.name: p.read_bytes() for p in files})
weights = {"SPY": Decimal(".8"), "BIL": Decimal(".2")}
for frequency in Rebalance:
    result = simulate_portfolio(
        dataset, weights, frequency=frequency,
        first_session=schedule[0].fill_session,
        starting_cash_usd=settings.starting_cash_usd,
    )
    print(frequency, result.ending_wealth_usd, result.fees_usd, result.turnover)
```

This short case stays within December. Every schedule pays $0.05 at entry and ends at about $99.991020 through a distribution and reverse split. The calendar boundary examples in [the tests](tests/test_portfolio.py) show when the paths diverge.

## Mandate and timing

- Supply a nonempty symbol-to-Decimal mapping. Weights must be nonnegative and sum to exactly one. All symbols, including zero-weight references, require aligned bars. Results use sorted symbols.
- The engine checks the normalized bar hash, schema, installed calendar version, XNYS closing timestamps, prices, volumes and chronological coverage by symbol. Both price references must identify positive row numbers in declared sources. The caller supplies the source hashes and snapshot ID. The simulator has no original files to authenticate those values. Optional `first_session` and `last_session` are inclusive dates. Defaults span the earliest through latest selected observation. Missing sessions raise an error. No prices are filled in.
- Commit weights before the window. Invest at the first regular close. `Rebalance.BUY_AND_HOLD` is the default. `MONTHLY`, `QUARTERLY` and `ANNUAL` reset at the first regular close of each new calendar period. Positions held before that close earn the entire interval return. There is no terminal liquidation.
- Dollar sleeves compound from their last trade using adjusted-close ratios. Distributions are already included. The ledger records raw closes as fill proxies. The model assumes fractional holdings and exact target weights at the closing auction. It omits taxes, capacity and execution uncertainty.

## Accounting and audit

Default starting cash is $10,000. Every purchase and sale costs 5 basis points by default. Both settings take Decimal values. At entry, divide cash by one plus the fee rate. On later resets, solve for investable wealth `x` after costs using marked balances `m`, target weights `w` and fee rate `c`.

```text
x + c × sum(abs(w[i] × x − m[i])) = sum(m)
```

The solver reclassifies any proposed purchases that become sales after fees. For example, $100 and $50 reset to equal weights at 1% cost per leg. Selling $25.25 and buying $24.75 leaves $74.75 in each sleeve and pays $0.50 in total fees. All calculations use 50-digit Decimal arithmetic. A scheduled reset skips trades when every weight is within `1e-45` of target. Cash and signed trades must reconcile within `1e-45` of pretrade wealth at every close. Entry and rebalance allocations are also checked against the post-fee targets.

- The immutable result carries the snapshot ID, assumptions and a session ledger. Each sleeve records earned and closing weights, marked and closing dollars, signed trade dollars, prices and source rows. A scheduled `rebalance` can have zero turnover.
- Daily turnover divides the absolute value of all legs by pretrade wealth. Total turnover sums these fractions, including entry. Gross interval return precedes that close's fees. Net return includes them. Entry starts from cash.
- Maximum drawdown includes starting cash in the running peak. CAGR uses elapsed days divided by 365.25 and is unavailable for a single close. Serialize with `quantlab.codec.json_bytes(result)`.
- [Diversification analytics](DIVERSIFICATION.md) uses the same data checks and examines constant-weight exposure before costs.

Run `python -m unittest discover -s tests -p test_portfolio.py -v` for the offline checks.
