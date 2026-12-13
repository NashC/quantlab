# Portfolio decision dashboard

Preview the [four-portfolio study](PORTFOLIO_STUDY.md) offline using invented prices. Open the resulting HTML file locally.

```sh
uv run --locked --offline python -m quantlab market-study demo > /tmp/quantlab-study-demo.html
```

The synthetic example uses 753 closes from January 2022 through December 2024. It shows hashes for the demo settings and synthetic snapshot. Only registered studies display registration and release IDs. The example misses the opening close for the calendar 2022 comparison, so that window shows **Unavailable**.

For a registered historical study, set `QL_HOME`, `STUDY_SHA256`, `EVENTS_DIR` and `PRIVATE_DIR` to the private archive, completed study ID, independent action evidence and private export directory. Export on the recorded code revision and environment. Replay checks the registration, release, results and archived dashboard before printing HTML.

```sh
umask 077
uv run --locked --offline python -m quantlab market-study replay "$STUDY_SHA256" \
  --events "$EVENTS_DIR" --dashboard > "$PRIVATE_DIR/$STUDY_SHA256.html"
```

## Reading the report

- **Decision** uses the passive portfolio minus the candidate for both maximum loss and annualized growth. A positive first difference means a shallower candidate drawdown. A negative second difference means faster candidate growth. Open **Decision inputs and sources** for unrounded fractions and identifiers.
- **Performance** shows the 5 bp entry case. Choose wealth, drawdown or rolling return and inspect closes with the pointer, touch or the slider’s arrow keys. Rolling returns compare closing balances 252 trading intervals apart. The first available value requires 253 closes. The browser uses floating-point values for plotting. Python calculates the decision with decimal arithmetic.
- **Cost sensitivity** displays all four portfolios with 15 bp entry costs. **Allocation drift** compares entry and final weights at the primary cost. Portfolios hold their original investments through the cutoff.
- **Intermediate Treasuries versus bills** isolates the effect of replacing 20% of starting wealth in BIL with IEF. Both portfolios start at 60% SPY and pay 5 bp. Wealth and CAGR show candidate minus defensive. Drawdown relief shows defensive maximum loss minus candidate maximum loss. Positive values favor the candidate. This comparison leaves the 80/20 decision rule unchanged.
- **Largest drawdown and recovery** uses each portfolio’s own dates and includes pre-entry cash. **Shared stress windows** measures each portfolio over SPY’s largest decline and three fixed periods. Each window uses the portfolio's own balance at the start as its denominator.
- On small screens, swipe a table sideways to inspect additional columns. Keyboard users can focus a table and scroll horizontally with arrow keys.
