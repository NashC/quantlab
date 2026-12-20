# P47 · Does the threshold advantage survive delayed trading?

The 20% threshold beat monthly bond resets on annualized growth at zero and one session of delay. It fell behind at five sessions while retaining a smaller maximum drawdown. The global threshold trailed monthly growth at every tested lag.

## Paired results for 2011–2025

Differences are threshold minus monthly under the same delay. Positive drawdown differences indicate a deeper loss. Growth and drawdown differences use unrounded values in percentage points.

| Basket | Sessions late | Monthly growth | Threshold growth | Growth difference | Drawdown difference | Three-year growth wins |
|---|---:|---:|---:|---:|---:|---:|
| Bonds | 0 | 2.6694% | 2.7314% | +0.0619 | −1.1286 | 3/5 |
| Bonds | 1 | 2.6194% | 2.6784% | +0.0590 | −0.9868 | 3/5 |
| Bonds | 5 | 2.6130% | 2.5411% | −0.0719 | −0.6598 | 3/5 |
| Global | 0 | 3.7868% | 3.7037% | −0.0831 | −0.2104 | 4/5 |
| Global | 1 | 3.8663% | 3.7784% | −0.0879 | −1.2773 | 3/5 |
| Global | 5 | 4.0542% | 3.6051% | −0.4491 | +2.8304 | 2/5 |

A window win counts any strict growth lead. Magnitudes matter. The global threshold won four of five windows on schedule but lost over the full period.

## Scope and verification

1. P47.1 starts each account at $10,000 in 2008 and keeps the first entry unchanged. All subsequent selected orders execute at the scheduled close or one or five trading sessions later. Prior holdings keep earning returns until execution. Purchases and sales each cost 5 bp per dollar.
2. P47.2 independently identifies the fill session within each month, advances holdings with total return indices and solves post-cost balances by bisection. All seven scheduled accounts must match their archived ledgers.
3. P47.3 compares growth, maximum drawdown, cumulative costs and strict growth wins across five disjoint three-year windows. Scoring begins in 2011 without resetting the accounts.
4. P47.4 replays the [P45 source](P45_QUOTE_PLAN.md) for its seven account schedules. The three quarterly controls are included. The two [P46](P46_QUOTE_PILOT.md) windows supplied no observed prices.
5. P47.5 reports 21 paths, 14 comparisons against each account’s own schedule and six threshold comparisons. Local replay at `0d6e362` reproduced the receipt and HTML. Encrypted recovery and integration passed at `d0aa8b7`. The audit reconstructed 21 daily paths and verified all 20 comparisons using exact fractions. Recovery used 37 files and five input bundles and matched the saved HTML and P45 request CSV.

The original monthly targets and trade decisions stay fixed. A live threshold rule might make different decisions after a delayed fill. Test that feedback separately before drawing conclusions about implementability. This is retrospective sensitivity analysis using repeated history. It supplies no evidence of actual execution prices or an optimal delay.

## Reproduce

Use the verified P45 result digest, followed by the returned plan and result identifiers.

```sh
umask 077
uv run --offline --locked python -IB -m quantlab explore execution-delay freeze --quote-plan-sha256 "$P45"
uv run --offline --locked python -IB -m quantlab explore execution-delay run --sha256 "$PLAN"
uv run --offline --locked python -IB -m quantlab explore execution-delay replay --sha256 "$RESULT"
```
