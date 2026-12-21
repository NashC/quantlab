# P53 · Fixed bill reserves

In the 2011–2025 comparison, fixed bill targets of 50% and 60% for bonds and 40% globally delivered higher annualized growth and smaller maximum drawdowns than P52 scaled equal weights at all three delays. Global 40% won on growth in only two of five nonoverlapping three-year windows at each delay. The grid was set after inspecting P52. These retrospective comparisons cannot identify an optimal allocation.

## Results at the scheduled close

| Basket | BIL rule | CAGR | Maximum drawdown | Realized downside |
|---|---|---:|---:|---:|
| Bonds | Scaled | 1.912% | 9.374% | 1.731% |
| Bonds | 50% | 2.097% | 8.815% | 1.734% |
| Bonds | 60% | 1.947% | 6.986% | 1.387% |
| Global | Scaled | 3.473% | 25.832% | 6.727% |
| Global | 40% | 3.768% | 24.822% | 6.533% |
| Global | P51 downside weights | 3.800% | 24.029% | 6.899% |

The 50% bond account had slightly higher realized downside despite a smaller maximum drawdown. Globally, P51 downside weighting retained a small growth and drawdown advantage over fixed 40% BIL at the scheduled close. The report includes the complete grid.

## Methods

1. P53.1 fixes BIL at 20%, 30%, 40%, 50% or 60% monthly. Split the balance equally, distributing residual units by ticker.
2. P53.2 subtracts BIL daily total return from each net portfolio return. Replace gains relative to BIL with zero, average squared shortfalls over all scored sessions and take the square root after multiplying by 252.
3. P53.3 independently checks every target and rebuilds shortfalls from daily wealth and BIL index ratios, including the first return of each window.
4. P53.4 compares five fixed targets with P51 downside weights and P52 scaled equal weights at delays of zero, one and five sessions. Keep entry fixed, warm up in 2008–2010 and charge 5 bp per dollar traded. Reconcile all three previously simulated accounts per basket and delay.
5. P53.5 reports all 42 paths. Local replay at 6571f34 matched receipt and HTML. Offline Chrome passed at 1360, 390 and 320 pixels. At f650d65, encrypted recovery verified all 42 paths and the saved report from 49 files across five bundles. Independent checks included pooling the five windows by session count. Integration passed 2,009 Python tests across Mac and Pi, 29 JavaScript tests and 243 Chrome checks.

## Reproduce

Use the P52 result followed by each returned identifier.

```sh
umask 077
uv run --offline --locked python -IB -m quantlab explore fixed-reserves freeze --match-sha256 "$P52"
uv run --offline --locked python -IB -m quantlab explore fixed-reserves run --sha256 "$PLAN"
uv run --offline --locked python -IB -m quantlab explore fixed-reserves replay --sha256 "$RESULT"
```
