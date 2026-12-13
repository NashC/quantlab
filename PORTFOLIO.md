# Fixed-weight portfolio simulation

Use `quantlab.portfolio.simulate_portfolio` to compare an initial allocation left to drift with the same allocation reset on a calendar schedule. This exploratory API accepts **synthetic** `ValidatedDataset` inputs only. It reads no archive, generates no signals and makes no experiment decisions. Market observations remain ineligible until separately qualified.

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
