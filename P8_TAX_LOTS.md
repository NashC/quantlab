# P8.4 · Synthetic tax lots

Run the four-close example offline from the repository root.

```sh
uv run --locked --offline python -m quantlab.tax_lots
uv run --locked --offline python -m quantlab.tax_lots --fee-bps 5
```

The table uses the default zero trading charge. The two paths start with $1,000 and trade identical share quantities. FIFO sells the oldest shares first. Highest basis sells the most expensive shares first, breaking ties by purchase time. Both scenarios use invented rates of 18% on distributions and 24% on each positive realized lot gain, falling to 12% at an age of two closes. Losses receive no credit and never offset another lot. These conventions illustrate timing effects only. They have no jurisdictional meaning.

| Ending USD | FIFO | Highest basis |
|---|---:|---:|
| Wealth before tax | 1,130.00 | 1,130.00 |
| Tax paid | 10.62 | 7.02 |
| Wealth with positions open | 1,119.38 | 1,122.98 |
| Additional tax if sold | 8.88 | 12.48 |
| Wealth after hypothetical sale | 1,110.50 | 1,110.50 |

In this example the $3.60 difference while invested disappears on liquidation. The last sale is hypothetical and leaves the ledger intact.

## Inputs and accounting

Call [simulate](src/quantlab/tax_lots.py) with a sequence of synthetic `Close` rows, positive `starting_cash`, a `Rates` object with fractional rates and a positive integer maturity, and `method="fifo"` or `"highest_basis"`. Each row represents one successive close, including rows without trades. Use finite Decimal amounts with magnitude below 10¹⁵ and up to 12 fractional places.

- Supply a positive **price excluding distributions** for every asset on every row. Total-return prices would count income twice. Use a constant share basis without splits.
- Enter nonnegative distributions per share separately. The prior position receives cash before that close's signed share trades. Positive orders create lots, negative orders sell shares. Missing trades or distributions mean zero.
- Set `fee_bps` to a Decimal rate from zero up to, but excluding, 10,000 bp. Fees increase purchase basis and reduce sale proceeds. The ledger deducts them once in cash. Gross wealth excludes charges, pretax wealth includes charges and after-tax wealth also subtracts taxes paid. Hypothetical liquidation deducts fees on remaining positions and taxes any remaining positive lot gains after fees.
- Pay taxes immediately from cash. Same-close sales can fund purchases. The simulator rejects short sales and negative closing cash. Idle cash earns zero. Orders, prices and distributions stay fixed across comparisons. No automatic reinvestment, financing or personal tax rules apply.
- At every close the simulator checks that cash plus positions plus paid taxes equals both the independently marked pretax path and starting capital plus distributions, realized gains and unrealized gains. Decimal calculations retain fractional cents. Each sale records its original lot, basis, proceeds, gain and tax.

This standalone demonstration uses invented assets and stays separate from historical qualification, registered studies and the pretax stress dashboard.
