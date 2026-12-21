# P56 · Does the same momentum rule travel?

**Decision.** Keep both passive comparisons. In 2017–2025 momentum grew more slowly than both controls in all four markets at both fee levels. QQQ had the clearest tradeoff. At 5 bp its maximum drawdown shrank by 5.60 percentage points relative to monthly rebalancing, while annualized growth fell by 0.82 points. Mean QQQ exposure also fell from 80.10% to 70.51%. These results leave the value of timing unresolved.

## P56.1 · Freeze before scoring

Replicate [P19](P19_STRATEGIES.md) on SPY. Include every other risky ETF in the three retained P18 bundles with a common SPY and BIL history. QQQ, GLD and EFA each form a separate pair with BIL. These are previously examined, overlapping histories from one provider. The 900-receipt projection lag on the frozen inputs describes the historical checkpoint. Empty GLD dividend and split responses and the empty SPY split response remain single-source assumptions. The accounts use ex-date reinvestment even when adjusted prices follow another convention.

## P56.2–3 · Apply the rule and controls

Use the 252-session trailing total return through the previous month end. At the next session close set the ETF target to 80% for a strictly positive signal or zero otherwise. Put the balance in BIL. Start with $10,000 on January 3, 2017 after warm-up from December 31, 2015. Carry holdings between fills and across calendar years through December 31, 2025. Hold buys the same initial 80/20 allocation in every market and lets it drift. Monthly resets to 80/20 at each scheduled close. Charge 5 or 15 bp on every dollar traded including entry. No terminal sale.

| ETF | Fee bp | Momentum | Hold | Monthly |
|---|---:|---:|---:|---:|
| SPY | 5 | 9.91 / 27.34 | 13.17 / 28.90 | 12.53 / 27.34 |
| QQQ | 5 | 16.40 / 23.18 | 18.55 / 32.63 | 17.23 / 28.77 |
| GLD | 5 | 8.35 / 24.48 | 13.46 / 19.09 | 12.69 / 17.73 |
| EFA | 5 | 2.93 / 33.64 | 7.87 / 28.28 | 7.81 / 27.55 |
| SPY | 15 | 9.77 / 27.34 | 13.16 / 28.90 | 12.50 / 27.34 |
| QQQ | 15 | 16.29 / 23.18 | 18.54 / 32.63 | 17.19 / 28.79 |
| GLD | 15 | 8.02 / 25.45 | 13.45 / 19.09 | 12.66 / 17.75 |
| EFA | 15 | 2.73 / 34.07 | 7.85 / 28.28 | 7.79 / 27.56 |

Each cell gives annualized growth / maximum drawdown in percent. Larger drawdowns are worse. All cases are exploratory. No formal or prospective approval follows.

## P56.4–5 · Verify and replay

The independent checker reconstructs raw close, split and cash growth factors and checks 108 next-close decisions per ETF against the exchange calendar. It rebuilds all 24 ledgers. The two original 5 bp SPY ledgers must also match P19 exactly. The first verification stopped on scientific notation for a small SPY return. The correction preserved the same numerical tolerance and settings. At `b465a1f` a separate NumPy check matched all 384 summary values. Local replay reproduced the result and page. The offline page includes annual returns, exposure, costs, turnover and all source warnings.

```sh
quantlab explore momentum-transfer freeze --momentum-sha256 "$P19_RESULT"
quantlab explore momentum-transfer run --sha256 "$PLAN"
quantlab explore momentum-transfer replay --sha256 "$RESULT"
.venv/bin/python -IB collector/backup/audit_strategy.py --momentum-transfer \
  --sha256 "$RESULT" --saved-report-sha256 "$REPORT" --out "$NEW_PRIVATE_PROOF"
```

Run on a clean checkout. Keep the freeze and run on the same revision. Use the retained result and page hashes for recovery after backup.

Encrypted recovery at `b465a1f` verified 18 restored files, all 24 accounts and the original HTML digest. The first backup rejected a changing source. Both collector and research checks passed on retry.
