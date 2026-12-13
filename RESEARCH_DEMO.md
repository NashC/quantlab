# Synthetic walk-forward example

Run one chronological split using the portfolio dashboard's invented prices. The demonstration joins allocation, scenario simulation, portfolio accounting and statistical validation. All observations are synthetic. It cannot register, score or authorize a market study.

```sh
uv run --locked --offline python -m quantlab.research_demo | python3 -m json.tool
```

1. **Fit** from January 3, 2022 through December 29, 2023. Construct risk parity mandates for SPY, IEF and BIL labels at covariance shrinkage fractions of 0, 0.5 and 1. The common 60% cap can prevent exact risk parity. The equal-weight control uses the same assets and cap.
2. **Simulate** each fixed mandate and the control using only that training window. The [scenario models](RISK_SIMULATION.md) share draws across portfolios within each model. Each model generates 1,000 paths spanning 251 intervals. Shrinkage affects the initial weights only. All portfolios face the same unmodified price history for scenario calibration.
3. **Observe** each portfolio starting at the next XNYS close, January 2, 2024. Buy and hold one unit of initial wealth through December 31, 2024 with zero fees, matching the scenario convention. The first return ends January 3. The overnight move into entry and the zero entry mark are excluded.
4. **Compare** all three settings to the common control over the same 251 intervals. The paired block procedure measures the arithmetic mean of daily simple excess returns and adjusts the three one-sided tests together using Holm's method. A test of positive excess return does not establish drawdown protection. There is no automatic selection or retraining.

The JSON keys `0`, `0.5`, `1` and `equal_weight` identify the same mandates in `scenarios` and `observed`. Compare simulated terminal wealth multiples and maximum drawdown ranges with the single subsequent path for each. `inference` uses the observed path only. A snapshot hash identifies the complete synthetic input, including later observations. Changing a future price changes this hash while leaving fitted weights and scenario calculations unchanged.

One split on invented prices exercises the software. It cannot measure the reliability of a real allocation rule or establish calibration across market conditions.
