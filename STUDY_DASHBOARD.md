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

## Robustness diagnostics

The report uses the 5 bp ledgers. The replayed JSON also contains `results[fee].robustness` for both cost assumptions. These are descriptive summaries of the original holdings. They do not reset portfolio weights, rerun the strategy or change the decision.

- **Rolling comparisons** use 252, 756 and 1,260 close-to-close intervals as approximate one-, three- and five-year horizons. Total returns start at the post-entry close, so the initial fee is already paid. A window requires both endpoints and all intervening XNYS sessions. Each row shows its own worst window and the passive return over those dates. Equal minima use the first occurrence. Beat 80/20 counts strict wins divided by all available windows including ties. Overlapping windows share observations. Wins, ties and losses use exact ratios of the recorded ledger balances.
- **Versus 80/20** compares returns over the same dates before finding the median and worst gaps in percentage points. A gain can still be the worst relative window. For example, gaining 15% while the benchmark gains 40% leaves a gap of −25 percentage points. The table identifies both portfolios’ returns on those dates.
- **Daily capture** divides each portfolio's arithmetic mean return by the passive 80/20 mean on the same up or down days. Flat benchmark days and entry are excluded. A missing group is unavailable. For example, a 0.6% average loss on days when the benchmark loses 1% on average gives 60% downside capture.
- **Underwater time** includes entry costs. A return to the previous high ends a spell. A tied high resets the peak date. Elapsed calendar days start at that peak and end at recovery or the final close. The initial cash peak uses the entry date. Below high counts strictly lower closes. Longest uses calendar days and keeps the first tie. An open spell is still in progress and its duration is a lower bound. The deepest loss may occur during a different spell. The recovery median and count include only completed spells and measure calendar days from the peak. Excluding unfinished spells can make recovery times look shorter.
