# QuantLab research agenda

[Development roadmap](ROADMAP.md) · [Treasury protocol](PORTFOLIO_STUDY.md) · [General study workflow](RESEARCH.md) · [Research grades](RESEARCH_GRADES.md)

**The objective is to learn which portfolio choices justify their cost and complexity.** These are proposed retrospective questions, with no historical scores or authorizations implied. Q1 has a fixed draft protocol. Q2 has a proposed configuration below. Record both questions and prior exposure before reviewing overlapping outcomes. Each requires its own approved inputs, owner registration and decision to run.

## First decision

Compare a 60% SPY / 20% IEF / 20% BIL portfolio with 80% SPY / 20% BIL. Buy and hold from May 30, 2007 through December 11, 2026. Use 60% SPY / 40% BIL to distinguish the effect of intermediate Treasuries from simply reducing equity exposure. Include SPY alone for context.

Under the [proposed decision rule](PORTFOLIO_STUDY.md#decision), advance to consideration for prospective observation only when maximum drawdown falls by **at least 5 percentage points** and annualized growth costs **at most 1 percentage point** versus passive 80/20. Use full precision at the 5 bp entry fee. The 15 bp run is a sensitivity check. Both runs together form one study. A valid miss keeps the passive baseline. A failed data or replay check leaves the study unscored.

## Q2 draft for owner review

**Which equity weights merit further investigation?** Use the same dates as Q1 and a separately qualified [buy-and-hold release](RESEARCH.md) for SPY and BIL. Compare 40%, 60%, 80% and 100% initial SPY, investing the remainder in BIL. Let weights drift. The proposed starting cash and entry cost match Q1’s primary case. The general runner reconstructs returns from reviewed actions and raw prices. Its 80/20 series cannot substitute for Q1’s adjusted-price comparator.

**Primary contrast for owner review.** Compare 60% with 80% SPY to isolate the cost of reducing equity exposure by the same 20 percentage points as Q1, using bills alone. Report the 80% mix’s maximum drawdown magnitude minus the 60% mix’s, and its annualized growth minus the 60% mix’s, in percentage points. Positive values mean loss relief and growth sacrificed respectively. Show the same differences for 40% and 100% as context.

Use both price paths. If they disagree on the direction of either primary difference, leave the trade-off unresolved. The initial study describes the trade-off. Any choice to advance an allocation needs the owner’s acceptable growth cost and required relief recorded before scoring. Keep the 80/20 baseline unless that decision has been specified. Report all four allocations, including ties.

<details>
<summary>Proposed general-study configuration for Q2</summary>

```json
{
  "schema": 1,
  "starting_cash_usd": "10000",
  "fee_bp": "5",
  "slippage_bp": "0",
  "benchmark": "spy80",
  "rolling_sessions": 252,
  "stress": [],
  "portfolios": {
    "spy40": {"weights": {"SPY": "0.4", "BIL": "0.6"}, "frequency": "buy_and_hold"},
    "spy60": {"weights": {"SPY": "0.6", "BIL": "0.4"}, "frequency": "buy_and_hold"},
    "spy80": {"weights": {"SPY": "0.8", "BIL": "0.2"}, "frequency": "buy_and_hold"},
    "spy100": {"weights": {"SPY": "1"}, "frequency": "buy_and_hold"}
  }
}
```

The [engine](RESEARCH_ENGINE.md) takes the dates and eligible symbols from the verified release. The 5 bp fee represents total assumed entry friction. No extra slippage is added. The rolling series is descriptive. This configuration contains no approval or owner statements.

</details>

## Ten questions in priority order

| ID | Question | Comparison and next dependency |
|---|---|---|
| Q1 | Does adding intermediate Treasuries cushion drawdowns at an acceptable growth cost? | Use the four fixed portfolios above with one eligible paired release. Confirm all eight ledgers and the decision. |
| Q2 | How do growth and drawdown change with equity exposure? | Use the [proposed four mixes](#q2-draft-for-owner-review). Check eligibility independently even when IEF remains blocked. |
| Q3 | Does longer Treasury duration improve protection? | Compare TLT with IEF at identical starting bond, equity and bill weights. Qualify the common period before examining stress episodes. |
| Q4 | Does gold add useful diversification? | Specify the GLD weight and its funding source in advance. Include a control with the same starting equity weight. Verify GLD’s action history. |
| Q5 | Does international equity diversify US equity risk? | Replace a fixed share of SPY with EFA, then examine EEM under a predefined comparison plan. Hold total initial equity exposure constant. |
| Q6 | Does periodic rebalancing justify its costs? | Compare holding, monthly, quarterly and annual resets on the same allocation. Require a periodic release and reconcile drift, turnover and both trade legs. |
| Q7 | Do inflation-protected bonds improve resilience? | TIP is outside the [ten supported funds](src/quantlab/history_coverage.py). Version the eligible universe without changing earlier manifests. Qualify TIP and a duration-aware nominal control, then use predefined inflation periods. |
| Q8 | Does risk parity improve on fixed weights? | Compare with equal and fixed weights under matched constraints, costs and dates. Estimate inputs using only prior observations and evaluate later periods. |
| Q9 | Does minimum variance survive estimation error? | Freeze windows, covariance methods and constraints. Compare with simple controls on the same walk-forward periods and report turnover and weight instability. |
| Q10 | Does volatility targeting reduce downside after trading costs? | Compare with fixed exposure. Require a separately approved signal workflow, dated inputs, next eligible fills, realistic costs and a record of all trials. |

Start with Q1 or Q2 as evidence permits. If Q3–Q5 need additional histories, move Q6 forward only after a separate [periodic qualification](RESEARCH_POLICY.md) passes. Q8–Q10 need historical fitting and execution support in P17–P18. The fixed-weight runner cannot test adaptive allocations. The [47-fund inventory](ETF_UNIVERSE.md) is retrospective and cannot establish a historically investable universe.

## What counts as progress

| Result | What to record | Count toward the milestone? |
|---|---|---|
| Blocked, missing evidence, synthetic rehearsal or failed replay | Failed check and condition for retry | No |
| General runner returns `REVIEW`, even on an exact replay | Investigate sensitivity, benchmark ranking or trade direction differences. Preserve both paths. | No |
| Q1 confirmed, or Q2 returns `COMPLETE` with an exact replay and both price paths agree on the direction of each primary gap | Record the decision and limitations. A valid rejection counts. | Once per distinct question |

- **After one study**, recover the recorded inputs, revision and environment from a private backup and reproduce the result offline. Record what the owner learned and whether the passive alternative remains preferable.
- **After three studies**, compare hands-on review time, new source requests, incremental spend, evidence reused and recurring blockers. Automate the most costly repeated step.
- **After ten studies**, review all outcomes together, including negative findings. Decide which questions justify prospective observation, further research or closure.

Apply equivalent completion checks to later studies. Keep fee variants, parameter sweeps and reruns together. A repeat on the same historical sample supplies no new out-of-sample evidence.

For every study preserve the question, decision rule, prior exposure and trials, benchmark, costs, dates, dataset and policy versions, approval, registration, software revision, ledger fingerprints, replay status, unresolved limitations and owner decision in the private record. Keep the archived trend experiment separate.
