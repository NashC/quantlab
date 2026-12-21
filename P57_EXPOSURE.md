# P57 · How much did lower exposure explain?

**Keep the passive controls.** In 2017–2025 only QQQ showed both higher annualized growth and a smaller drawdown than a constant target with the same average ETF exposure across all six cost and delay settings. Excluding 2022’s realized contribution reversed the growth lead in all six. This is too dependent on one year to justify prospective observation.

## P57.1 · Frozen question

Retain all four [P56](P56_MOMENTUM.md) pairs and the same BIL reserve. Replay the original study before scoring. Use 5 and 15 bp per dollar traded, including entry, with no terminal sale. All accounts start January 3, 2017 with $10,000. Keep the 252-session rule, the original price and action records, and their single-provider warnings. Only timing and the benchmark definition vary.

## P57.2–3 · Match exposure and vary execution

Start every account at the original entry close. Delay the next 107 monthly orders by zero, one or five trading sessions, without updating the original signal. Compare against monthly 80/20 and a second monthly control with a constant target solved separately for each ETF, delay and cost. The mean of actual closing ETF weights, excluding the final mark, must match momentum to within 1e-10. This includes drift between monthly fills. It uses future observations and is for retrospective attribution only.

At 5 bp with no additional delay, each pair below gives momentum first and the matched control second. All values are percentages.

| ETF | Mean ETF weight | Annualized growth | Maximum drawdown |
|---|---:|---:|---:|
| SPY | 69.80 | 9.91 / 11.26 | 27.34 / 23.98 |
| QQQ | 70.51 | 16.40 / 15.48 | 23.18 / 25.57 |
| GLD | 56.16 | 8.35 / 9.58 | 24.48 / 12.48 |
| EFA | 57.90 | 2.93 / 6.42 | 33.64 / 20.21 |

QQQ’s monthly 80/20 control grew at 17.23% with a 28.77% drawdown. Lower exposure accounts for part of the drawdown reduction. At matched average exposure, momentum still had higher annualized daily volatility (16.40% versus 15.99%). Equal average ETF weights leave differences in risk.

## P57.4–5 · Reproduce and interpret

Check the raw signals, execution dates, holdings, costs and net returns independently. The zero-delay strategy and monthly ledgers must reproduce P56 exactly. Each comparison splits cumulative net log growth versus monthly 80/20 into momentum minus matched and matched minus monthly. The first term includes differences in trading costs. Compare the realized log growth gaps after omitting each year in turn. Positions and targets stay fixed, so these omissions measure sensitivity without simulating different histories. The 24 comparisons share observations. No statistical significance or independent replication is implied.

```sh
quantlab explore exposure-match freeze --transfer-sha256 "$P56_RESULT"
quantlab explore exposure-match run --sha256 "$PLAN"
quantlab explore exposure-match replay --sha256 "$RESULT"
.venv/bin/python -IB collector/backup/audit_strategy.py --exposure-match \
  --sha256 "$RESULT" --saved-report-sha256 "$REPORT" --out "$NEW_PRIVATE_PROOF"
```

Use the same clean revision for freeze and run. Record the plan and result hashes separately. At `a180a70`, execution took 72.17 seconds and replay took 71.11 seconds. The result and saved HTML matched. All 72 accounts passed independent checks. The report opens offline and shows year returns, volatility, costs and drawdowns.

The encrypted recovery audit restored 20 files, reproduced all 72 accounts and matched the original report digest. Full P57 integration remains pending.
