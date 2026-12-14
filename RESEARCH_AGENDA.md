# QuantLab research agenda

[Development roadmap](ROADMAP.md) · [Treasury protocol](PORTFOLIO_STUDY.md) · [General study workflow](RESEARCH.md) · [Research grades](RESEARCH_GRADES.md)

**The objective is to learn which portfolio choices justify their cost and complexity.** These are proposed retrospective questions, with no historical scores or authorizations implied. The first question has a draft protocol. Each remaining question needs its own specification before inspecting outcomes.

## First decision

Compare a 60% SPY / 20% IEF / 20% BIL portfolio with 80% SPY / 20% BIL. Buy and hold from May 30, 2007 through December 11, 2026. Use 60% SPY / 40% BIL to distinguish the effect of intermediate Treasuries from simply reducing equity exposure. Include SPY alone for context.

Under the [proposed decision rule](PORTFOLIO_STUDY.md#decision), advance to consideration for prospective observation only when maximum drawdown falls by **at least 5 percentage points** and annualized growth costs **at most 1 percentage point** versus passive 80/20. Use full precision at the 5 bp entry fee. The 15 bp run is a sensitivity check. Both runs together form one study. A valid miss keeps the passive baseline. A failed data or replay check leaves the study unscored.

## Ten questions in priority order

| ID | Question | Comparison and next dependency |
|---|---|---|
| Q1 | Does adding intermediate Treasuries cushion drawdowns at an acceptable growth cost? | Use the four fixed portfolios above with one eligible paired release. Confirm all eight ledgers and the decision. |
| Q2 | How do growth and drawdown change with equity exposure? | Compare 40%, 60%, 80% and 100% SPY with the remainder in BIL. Use 80% as the baseline. Independently check the two-fund release now, even if IEF remains blocked. |
| Q3 | Does longer Treasury duration improve protection? | Compare TLT with IEF at identical starting bond, equity and bill weights. Qualify the common period before examining stress episodes. |
| Q4 | Does gold add useful diversification? | Specify the GLD weight and its funding source in advance. Include a control with the same starting equity weight. Verify GLD’s action history. |
| Q5 | Does international equity diversify US equity risk? | Replace a fixed share of SPY with EFA, then examine EEM under a predefined comparison plan. Hold total initial equity exposure constant. |
| Q6 | Does periodic rebalancing justify its costs? | Compare holding, monthly, quarterly and annual resets on the same allocation. Require a periodic release and reconcile drift, turnover and both trade legs. |
| Q7 | Do inflation-protected bonds improve resilience? | Compare TIP with a specified nominal Treasury alternative. Document duration differences and define inflation periods before scoring. |
| Q8 | Does risk parity improve on fixed weights? | Compare with equal and fixed weights under matched constraints, costs and dates. Estimate inputs using only prior observations and evaluate later periods. |
| Q9 | Does minimum variance survive estimation error? | Freeze windows, covariance methods and constraints. Compare with simple controls on the same walk-forward periods and report turnover and weight instability. |
| Q10 | Does volatility targeting reduce downside after trading costs? | Compare with fixed exposure. Require a separately approved signal workflow, dated inputs, next eligible fills, realistic costs and a record of all trials. |

Follow the priority order when evidence permits. Q2 can become the first completed study if independently eligible. Q6 needs stronger data checks than buy and hold. Q8–Q10 depend on later capabilities in P17–P18. The [47-fund inventory](ETF_UNIVERSE.md) is retrospective and cannot establish a historically investable universe.

## What counts as progress

- **After one study**, reproduce the result offline from the recorded release, code and environment. Write down what the owner learned and whether the passive alternative remains preferable.
- **After three studies**, compare hands-on review time, new source requests, incremental spend, evidence reused and recurring blockers. Automate the most costly repeated step.
- **After ten studies**, review all outcomes together, including negative findings. Decide which questions justify prospective observation, further research or closure.

Count a distinct registered question once after successful replay. Keep fee variants, parameter sweeps and reruns together. Log blocked attempts with their retry conditions separately. Replaying a retrospective sample proves reproducibility. It supplies no new out-of-sample evidence.

For every study preserve the question, decision rule, prior exposure and trials, benchmark, costs, dates, dataset and policy versions, approval, registration, software revision, ledger fingerprints, replay status, unresolved limitations and owner decision in the private record. Keep the archived trend experiment separate.
