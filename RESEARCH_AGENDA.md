# QuantLab research agenda

[Development roadmap](ROADMAP.md) · [Treasury protocol](PORTFOLIO_STUDY.md) · [General study workflow](RESEARCH.md) · [Research grades](RESEARCH_GRADES.md)

**The objective is to learn which portfolio choices justify their cost and complexity.** These are proposed retrospective questions, with no historical scores or authorizations implied. Q1 has a fixed draft protocol. Q2 has a proposed configuration below. Record both questions and prior exposure before reviewing overlapping outcomes. Each requires its own approved inputs, owner registration and decision to run.

## Q1 Treasury substitution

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

## Treasury-reserve fallback

**Parked by owner direction.** The [roadmap](ROADMAP.md#from-evidence-to-the-first-result) governs reopening. Keep the original scope below.

**Question.** How much extra annualized growth and maximum drawdown would a 20% allocation to intermediate Treasury notes add to a Treasury bill reserve? Compare **80% BIL / 20% IEF** with **100% BIL**. Use buy and hold, $10,000 starting cash and a 5 bp entry fee with zero additional slippage in both paths. Report full-precision candidate-minus-baseline growth and drawdown magnitude in percentage points and show both paths. Resolve any disagreement in the direction of either contrast before counting the study. This draft describes a trade-off. Any proposed allocation change requires the owner's decision criteria before scoring.

**Fixed scope.** January 3, 2022 through December 11, 2026 covers the rate-hiking cycle and the subsequent period available in the retained capture. The choice was made before scoring. Interpret it as a recent rate-cycle study. The same [buy-and-hold version 1 policy](RESEARCH_POLICY.md) returned 1,241 sessions and two blocker lines, both for the original raw/adjusted pair's missing receipt. The scoped cash, adjustment and raw-price checks cleared. The mechanical split checks used archived EODHD records for both funds. Confirm the source lineage of those action records and review data rights before approving. Recheck the exact scope with the new receipt, then use the [general runner](RESEARCH.md#register-and-run) if eligible. Keep the window and benchmark fixed when retrying.

## Ten research questions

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

Question IDs identify protocols. Follow the [integrated roadmap](ROADMAP.md#next-milestones) for sequencing. Q6 requires [periodic qualification](RESEARCH_POLICY.md) for a formal study. Q8–Q10 need historical fitting and execution support in P19–P20. The [47-fund inventory](ETF_UNIVERSE.md) is retrospective. Use dated listings and availability records before admitting instruments to a historical signal universe.

### Match one exposure at a time

Use the same window, return construction, cost assumptions and eligible release for each candidate and its controls. The archive screen for May 30, 2007 through December 11, 2026 found EODHD price coverage for each proposed fund and no complete common Marilux pair for any of these three comparisons. Work the data gate for the next study before choosing the following one. The example 60/20/20 control below is a proposed research comparison. Freeze the control before scoring each experiment and document why it fits the decision. For Q4 and Q5, the same funding swaps can start from a qualified 80% SPY / 20% BIL baseline if that is the relevant control.

| Study | Proposed candidate and matched comparator | Question for follow-up analysis |
|---|---|---|
| Q3 · Duration | Replace 20% IEF with 20% TLT in 60% SPY / 20% IEF / 20% BIL. | If losses differ, separate Treasury and equity contributions over the same crisis dates. |
| Q4 · Gold | Fund 10 percentage points of GLD from the control's bill sleeve. Hold stock and Treasury note weights fixed. | Investigate whether the gold sleeve contributed during the drawdowns that drove the difference. |
| Q5 · International equity | Fund 15 percentage points of EFA from the control's SPY sleeve. Hold total equity and defensive weights fixed. Prespecify any EEM extension separately. | If loss relief varies, examine matched episodes and the sensitivity of stock correlations across them. |

### Validate systematic rules and paper observation

Start with one rule after there is a reproduced, relevant passive control. Specify observations and their availability times, eligible universe, lookback, decision schedule, benchmark, cost scenarios and stop criteria before reading held-out outcomes. Compare a signal to a fixed allocation on the same scoring windows. When a rule reduces exposure, freeze a matched static allocation using only the training window or a preset target before scoring the fold. Hold the passive benchmark fixed. Record which observations informed the match. Use the existing [walk-forward tests](tests/test_walk_forward.py) and [execution checks](tests/test_execution.py) to verify that fits see only prior data, new holdings earn returns only after eligible fills and commissions, spread and slippage are charged to the right leg. Choose nearby parameters and cost and delay assumptions before scoring. Compare net growth, drawdown, turnover and allocation stability by fold and on the linked out-of-sample path. Log every trial. Reassess any threshold breach or dependence on a single fold before advancing.

After historical replay and separate owner approval, freeze the rule and paper observation schedule. Retain decision and input timestamps, planned and observed fills, cash, cost, drift and missing or revised observations. Define the review horizon, risk limits and pause conditions before starting. Record a missed decision if a required input is stale or missing and follow the frozen holdings rule. Require an isolated recovery drill and a paper review before making another decision. The archived trend experiment keeps its original records.

## What counts as progress

Count verified portfolio questions here. Record [exploratory runs](ROADMAP.md#first-backtest) in the trial history, including earlier exposure to overlapping outcomes. Track descriptive studies and engineering checks separately.

| Result | What to record | Count toward the milestone? |
|---|---|---|
| Blocked, missing evidence, synthetic rehearsal or failed replay | Failed check and condition for retry | No |
| General runner returns `REVIEW`, even on an exact replay | Investigate sensitivity, benchmark ranking or trade direction differences. Preserve both paths. | No |
| Q1 confirmed, or the general runner returns `COMPLETE` for Q2 or the reserve study with an exact replay and price paths that agree on the direction of each primary gap | Record the decision and limitations. A valid rejection counts. | Once per distinct question |

- **After one study**, restore an encrypted checkpoint to a private location, verify the selected receipt and its inputs against the originals, then reproduce the result using the recorded code and locked environment. Use the [encrypted recovery audit](collector/backup/README.md#restore-and-replay-a-study) for either runner. For Q1, it verifies the restored issuer evidence and all eight ledgers and independently checks the decision. Record what the owner learned and whether the passive alternative remains preferable.
- **For the first three distinct studies**, record hands-on minutes per person for acquisition, evidence review, qualification, owner review and registration, run review, and restore verification. Track compute time and time waiting for evidence or approvals separately. Record requests, spend and reusable evidence. Record each attempt with its outcome and link to the evidence. After the third completion, total hands-on effort by stage and count how many distinct studies used each step. Automate the highest-cost repeated step and rerun its evidence checks on the recorded cases.
- **After ten studies**, review all outcomes together, including negative findings. Decide which questions justify prospective observation, further research or closure.

Apply equivalent completion checks to later studies. Keep fee variants, parameter sweeps and reruns together. A repeat on the same historical sample supplies no new out-of-sample evidence.

For every study preserve the question, decision rule, prior exposure and trials, benchmark, costs, dates, dataset and policy versions, approval, registration, software revision, ledger fingerprints, replay status, unresolved limitations and owner decision in the private record. Keep the archived trend experiment separate.
