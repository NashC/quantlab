# P48 · Do delayed trades change the next reset?

The bond threshold still lost its growth advantage at a five-session delay. In that case every decision matched the frozen schedule. With a one-session delay the rule added the September 3, 2024 decision and skipped October 1, 2024. This single shift raised annualized growth by 0.0674 percentage points relative to the frozen schedule.

## Results for 2011–2025

Growth is annualized. The final two columns give recalculated threshold minus monthly resets at the same lag in percentage points. Negative drawdown differences mean a smaller maximum loss. Decisions count months with a reset, including any replacements.

| Basket | Sessions late | Decisions | Added / skipped | Growth | Max drawdown | Growth gap | Drawdown gap |
|---|---:|---:|---:|---:|---:|---:|---:|
| Bonds | 0 | 46 | 0 / 0 | 2.7314% | 9.3152% | +0.0619 | −1.1286 |
| Bonds | 1 | 46 | 1 / 1 | 2.7458% | 9.2909% | +0.1264 | −0.9868 |
| Bonds | 5 | 46 | 0 / 0 | 2.5411% | 9.9984% | −0.0719 | −0.6598 |
| Global | 0 | 71 | 0 / 0 | 3.7037% | 28.6887% | −0.0831 | −0.2104 |
| Global | 1 | 71 | 0 / 0 | 3.7784% | 27.7928% | −0.0879 | −1.2773 |
| Global | 5 | 71 | 4 / 4 | 3.6278% | 28.5308% | −0.4264 | +2.5961 |

Both delayed global cases also changed five warmup decisions. The one-session global schedule matched the frozen schedule throughout scoring. Opening wealth and dollar costs differed, but growth differences were below numerical precision. The original receipt retains strict counts. The dashboard treats annualized return gaps within 10⁻⁴⁰ in fractional units as ties, consistent with the ledger audit. This gives five ties against the frozen rule for that case.

## Design and checks

1. P48.1 keeps monthly targets fixed. At each decision, drift the last selected target from its actual fill to the preceding close. Reset when half the sum of absolute weight gaps including BIL reaches 20%. Compare exact fractions before rounding.
2. P48.2 independently reconstructs prior weights from simulated holdings and checks required purchases, threshold ties, trade dates and filled weights. The 2008 opening trade stays fixed. Later fills wait zero, one or five sessions. The ledger charges 5 bp on buys and sells.
3. P48.3 records additions, skipped decisions and warmup changes separately. Check the growth difference against monthly resets by adding the effect of changing decisions to the frozen advantage.
4. P48.4 replays [P47](P47_EXECUTION_DELAY.md) before evaluating six revised paths. Identical decisions must reproduce identical account ledgers. An independent calculation checks each daily balance and trading charge.
5. P48.5 shows the revised accounts and both paired comparisons over the full period and five three-year windows. The report revision at `642705b` preserved the original result digest from `46c4946`. Encrypted recovery and full integration passed at `52ef0ac`. The restore verified 39 files, six recalculated paths, 21 P47 controls and the saved dashboard. The audit independently reconstructed every monthly holding.

The time periods have been examined repeatedly. Simulated closes and costs cannot establish achievable fills or prospective performance. Check the contribution of the single changed bond reset before drawing conclusions about robustness.

## Reproduce

Use the P47 result digest followed by the returned plan and result identifiers.

```sh
umask 077
uv run --offline --locked python -IB -m quantlab explore threshold-feedback freeze --delay-sha256 "$P47"
uv run --offline --locked python -IB -m quantlab explore threshold-feedback run --sha256 "$PLAN"
uv run --offline --locked python -IB -m quantlab explore threshold-feedback replay --sha256 "$RESULT"
```
