# P12.5 · Independent checks for retrospective studies

The [numerical suite](tests/test_research_independent.py) exercises the [study engine](RESEARCH_ENGINE.md) with invented instruments and prices. It runs during normal repository verification. To run it alone, use the locked research environment from the checkout root.

```sh
uv run --locked --offline python -B -m unittest discover -s tests -p test_research_independent.py -v
```

## What is independently calculated

The main fixture spans 66 sessions from December 29, 2025 through April 2, 2026. Three synthetic holdings experience cash distributions, a forward split and a reverse split. Two distributions occur on split dates. Explicit holidays, reset dates and the change in UTC close time define the expected schedule. Buy and hold, annual, quarterly and monthly portfolios each run at zero costs and with a 3.25 bp fee plus 1.75 bp of slippage per traded dollar. The eight cases cover 528 portfolio closes. Four more portfolios each omit at least one holding and cover another 264 closes, for 792 independent ledger comparisons. These include a single holding, two 80/20 mixes and a 50/50 mix on invented paths.

* The reference calculation holds exact fractional share counts and reinvests cash at each raw close. It ignores both adjusted prices and the index used by production. At a reset it enumerates all eight buy or sell combinations. Given a trade direction for each asset, cash conservation determines post-cost wealth directly. The calculation accepts a solution only when the implied trades satisfy every assumed direction.
* Each ledger is compared with those independent positions, trades, costs, weights, turnover, returns and wealth. The suite also checks cumulative and excess return, CAGR, annualized sample volatility, tracking error, seven-interval rolling comparisons, a stress window and closing weights. Expected risk uses exact second moments. Calendar growth uses logarithms and exponentiation. The numerical tolerance is 1e−42 times the larger of one and the absolute expected value.
* Every ordered peak and trough pair is checked for the worst decline. A separate eight-close case verifies equal peaks, repeated worst losses, exact recovery and an unfinished recovery when the stress window ends early.
* All rolling output fields are checked, including the benchmark return in the worst window, the start and end dates, the win rate and both legs of the worst excess return.
* The test independently serializes each ledger and checks its SHA-256. Reordering input mappings and changing ambient decimal precision and rounding must leave the entire canonical result byte-identical. The [workflow tests](tests/test_research_workflow.py) cover archived replay and tamper detection.

## Issue found

The original ledger audit could accept corrupted output fields for the raw close, total index or UTC close time when balances remained correct. The engine now checks the two emitted prices against the validated panel and the timestamp against the XNYS calendar before hashing. Three fault injections reproduce the old failure and verify rejection.

The review also reproduced acceptance of Boolean turnover and tiny negative holdings. The audit now requires canonical finite decimal strings, checks nonnegative costs and positions and bounds weights and drawdown before applying any rounding tolerance. Zero-target sleeves must have exactly zero marked value, trade, balance and weight. These are validation changes. Valid ledger arithmetic is unchanged.

These checks exercise synthetic arithmetic. They cannot establish the accuracy of historical prices, qualify any dataset or authorize a study.
