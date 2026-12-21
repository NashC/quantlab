# P52 · Matching downside risk above bills

At each delay, scaled equal weights earned more with a smaller maximum drawdown in the bond basket. The P51 downside portfolio earned more with a smaller drawdown globally. Growth differences were small for bonds. These are exploratory results from reused histories of surviving funds.

## P52.1–P52.3 · Estimate and verify the match

For every monthly decision use the preceding 126 sessions through the prior close. Apply the current P51 target weights to each day’s returns above BIL. Take the root mean square after setting positive portfolio excess returns to zero. Repeat with a fully invested equal basket excluding BIL. Divide the P51 estimate by the equal estimate to set risky exposure, capped at 80%. Allocate the rest to BIL. Retain 20% BIL during warmup until the window is available. A zero target goes entirely to bills. A positive target with zero equal risk uses the cap.

An independent calculation uses total index ratios and checks each reserve and allocation to 24 decimal places. In 2011–2025 neither basket hit the cap in 180 monthly decisions. Average target BIL was 54.45% in bonds and 38.86% globally. Maximum estimated daily risk differences rounded to zero at six decimal places in basis points. Realized downside can differ.

## P52.4 · Compare at the same execution delay

The accounts warm up from 2008 through 2010 and pay 5 bp per dollar traded. Delay monthly trades after entry without recalculating targets. Differences are P51 minus scaled equal weights in percentage points. Positive drawdown differences mean deeper losses. Wins count higher P51 growth in five consecutive three-year periods.

| Basket | Sessions | Annualized growth gap | Maximum drawdown gap | Wins |
|---|---:|---:|---:|---:|
| Bonds | 0 | −0.056 | +0.964 | 2 |
| Bonds | 1 | −0.052 | +0.973 | 2 |
| Bonds | 5 | −0.060 | +1.064 | 2 |
| Global | 0 | +0.327 | −1.803 | 3 |
| Global | 1 | +0.320 | −1.680 | 3 |
| Global | 5 | +0.310 | −1.451 | 4 |

Both reserve timing and fund weights differ. A fixed reserve control and realized risk comparison would help distinguish their effects. Historical results do not authorize prospective use.

## P52.5 · Offline report and replay

Use the P51 result followed by each returned identifier.

```sh
umask 077
uv run --offline --locked python -IB -m quantlab explore downside-match freeze --weights-sha256 "$P51"
uv run --offline --locked python -IB -m quantlab explore downside-match run --sha256 "$PLAN"
uv run --offline --locked python -IB -m quantlab explore downside-match replay --sha256 "$RESULT"
```

Local replay at f435cd4 reproduced the receipt and HTML. Real report checks passed in offline Chrome at 1360, 390 and 320 pixels. At aa19236 the independent rational audit confirmed the risk summaries. Encrypted recovery verified 47 files across five bundles, six scaled accounts, twelve reference accounts and the saved report. Integration passed 2,000 Python tests across Mac and Pi, 29 JavaScript tests and 237 browser checks.
