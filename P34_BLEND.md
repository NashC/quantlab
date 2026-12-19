# P34 · Does blending reduce dependence on a single lookback?

The prior [sensitivity comparison](P33_TAILS.md) informed this retrospective study on the same 2008–2025 period. P32 supplies the historical inputs. No new provider calls were needed.

| Workstream | Design |
|---|---|
| P34.1 | Average the 105, 126 and 147-session momentum targets before trading. Keep 20% BIL. Repeat with each horizon omitted. |
| P34.2 | Trade the net target monthly at 5 bp. Separately charge 15 bp or delay resets by one trading close after initial entry. Reproduce three single horizons and the diversified control at 5 bp. |
| P34.3 | Compare ranges across single and paired horizons and the maximum absolute shift from omitting one signal. Track growth, loss, turnover and dollar costs. |
| P34.4 | Rebuild the original P32 result and preserve order and ledger digests across 24 cases. |
| P34.5 | Compare all eight portfolios under each execution assumption in the offline report. |

| Monthly at 5 bp | Annualized growth | Maximum loss |
|---|---:|---:|
| Diversified | 4.96% | 28.45% |
| All three | 5.99% | 17.70% |
| Without 105 | 6.22% | 21.09% |
| Without 126 | 5.22% | 18.26% |
| Without 147 | 6.46% | 15.06% |
| 126 alone | 7.40% | 16.85% |

The spread in maximum losses narrowed from 9.10 percentage points across singles to 6.03 across pairs. Overlapping holdings can mechanically narrow this spread. The blend trailed the 126-session rule on both growth and loss. Tripling costs reduced blend growth to 5.57%. Delayed resets increased its maximum loss to 19.33%. Previously inspected history cannot validate a future trading choice.

## Reproduce

Use a clean checkout with the private P32 library. Set P32 to the downside result digest and PLAN and RESULT to the successive output digests.

```sh
umask 077
uv run --offline --locked python -IB -m quantlab explore blend freeze --downside-sha256 "$P32"
uv run --offline --locked python -IB -m quantlab explore blend run --sha256 "$PLAN"
uv run --offline --locked python -IB -m quantlab explore blend replay --sha256 "$RESULT"
```

Local replay reproduced the results and HTML. Encrypted recovery and full integration passed. Follow the P32 recovery procedure with `--blend`, P34 result and HTML digests, and a new private proof path.
