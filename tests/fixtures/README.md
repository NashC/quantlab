# Synthetic accounting reference

`accounting-bars.csv` contains invented daily bars for two familiar symbols. Its rows illustrate the normalized input. `accounting-case.toml` describes the two scheduled decisions and records expected values.

Use the supplied targets for this accounting test. The eight sessions are sufficient to check cash, distributions, splits and the fill boundary. Signal calculation needs its own warm-up fixture.

With 5 basis points charged per traded dollar, $100.05 buys $100 of SPY at the first fill. A $2 distribution reduces the raw close from $100 to $98. A 1-for-2 reverse split then changes it to $196. The adjusted close stays $196 throughout, so the marked value remains $100.

Selling SPY costs $0.05 and leaves $99.95. Buying BIL costs 0.0005 times the amount invested, so $99.95 ÷ 1.0005 buys $99.900049975… of exposure. BIL jumps from $100 to $110 before the switch. The account earns the change from $110 to $112.20 after the switch, finishing at **$101.898051** to six decimals.

The fixture checks accounting and schedule treatment. It contains no market observations or evidence about strategy performance.
