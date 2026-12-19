# P38 · Does a four-strategy mix improve the trade-off?

This retrospective comparison uses [P37](P37_OVERLAYS.md) country and real-asset targets with one shared BIL holding. It excludes the blocked sector universe. The four strategies share funds and signals. Prior work informed their selection.

| Workstream | Design |
|---|---|
| P38.1 | Split targets equally between groups. Test four strategies individually, a quarter each together, and four equal mixes omitting one strategy each. |
| P38.2 | Net ETF targets before trading. Execute all nine portfolios monthly at 5 bp, at 15 bp, and separately at 5 bp with resets one close later. Retain continuous balances from 2008 and score 2011–2025. |
| P38.3 | Compare daily net correlations and annualized volatility. Risk shares describe a hypothetical daily equal-weight combination. Actual monthly portfolio holdings drift between trades. |
| P38.4 | Count strict growth and drawdown wins across five disjoint three-year windows. Measure the effect of removing each component. |
| P38.5 | Show costs, turnover, average closing BIL exposure, dependence and paired gaps in an offline dashboard. |

## Monthly results at 5 bp

| Strategy | Annualized growth | Maximum loss | Mean BIL |
|---|---:|---:|---:|
| Diversified | 4.41% | 32.17% | 19.99% |
| Momentum | 4.45% | 31.86% | 19.99% |
| BIL filter | 3.26% | 25.78% | 35.85% |
| Risk cap | 2.77% | 26.56% | 37.10% |
| Four-way mix | 3.79% | 28.90% | 28.22% |

The mix beat diversified growth in one of five windows and reduced maximum drawdown in three. At 15 bp the mix earned 3.42% with a 30.04% maximum loss. A one-close delay produced 3.87% and 29.07%. Pairwise correlations ranged from 0.802 to 0.968. The mean component volatility divided by actual mix volatility was 1.038. A matched reserve comparison is needed to separate the effect of extra BIL from strategy diversification.

## Reproduce

Use a clean checkout with the private P37 library. Set P37 to the overlay result digest and PLAN and RESULT to successive output digests.

```sh
umask 077
uv run --offline --locked python -IB -m quantlab explore mix freeze --overlays-sha256 "$P37"
uv run --offline --locked python -IB -m quantlab explore mix run --sha256 "$PLAN"
uv run --offline --locked python -IB -m quantlab explore mix replay --sha256 "$RESULT"
```

Integrated at `3616881`. Independent calculations matched all 27 paths. Encrypted recovery restored 15 files and reproduced the dashboard byte for byte. Full integration passed. [P39](P39_MATCHED.md) compares the mix with equal baskets at similar reserve levels and estimated risk.
