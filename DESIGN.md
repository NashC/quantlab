# QuantLab | Is market timing worth the work?

**Design review · 12 December 2026 · No capital or spending authorized**

[Build roadmap and agent assignments](ROADMAP.md) · [Data purchases and collection](DATA.md) · [Evaluation protocol](PROTOCOL.md)

## 1. Recommendation

**Test one weekly paper decision.** Hold SPY above its 200-session average and BIL otherwise. Ask whether stepping out of equities buys meaningful protection at an acceptable cost. Compare the rule with staying invested and with putting a fifth in Treasury bills from day one. If a simpler allocation does as well, retire the rule.

| First workflow | Fit and competitive challenge | Evidence for one weekend of work |
|---|---|---|
| **Choose daily ETF histories and weekly decisions** | Uses your Python and experimentation skills. A public trend rule is easy to imitate. Treat this as a test of the lab. | Two free histories if coverage holds, a replayable decision and a low-maintenance prospective log. Historical performance can reject a poor tradeoff. Skill remains unknown. |
| Defer one-company forecasts | Corporate finance may be your more distinctive skill. You still need a reason to beat an informed baseline. | Public filings can support a low-cost model. As-published evidence and revision tracking take time, workload clusters around filings and a new forecast must await a release. |

**Confidence.** High that the inspected laptop suffices. Moderate that a real development report fits the weekend. A protected evaluation depends on the export and replay checks. No performance has been measured.

**Observed.** QuantLab started as an empty Dropbox directory without Git, instructions, code or project dependencies. The MacBook Pro has an M1 Max, 64 GB RAM, macOS 27.0.1 and about 10 GiB free at inspection. Git 2.42.0, Python 3.13.5, uv 0.7.9, NumPy and pandas were present. The inspected Python lacked exchange_calendars, DuckDB and PyArrow. The separate i7-13700KF desktop, NVIDIA GPU and Raspberry Pi remain uninspected. Buy nothing.

## 2. MVP contract

### Does a weekly trend exit improve on two passive choices?

Gradual repricing might allow an exit before losses deepen. Sudden drops and rapid recoveries could instead lock in a loss and miss the rebound. [Evidence from futures and forwards](https://fairmodel.econ.yale.edu/ec439/jpde.pdf) motivates the mechanism. Its relevance to these ETFs is uncertain.

| Register as `trend-v1` before opening price files | Fixed convention |
|---|---|
| Instruments | USD, [SPY](https://www.ssga.com/us/en/individual/etfs/state-street-spdr-sp-500-etf-trust-spy) for large US companies and [BIL](https://www.ssga.com/us/en/individual/etfs/state-street-spdr-bloomberg-1-3-month-t-bill-etf-bil) for 1–3 month Treasury bills. Inceptions 1993-01-22 and 2007-05-25. Both are survivors chosen today. No inference about historical ETF selection or constituents. |
| Development | SPY from 2007-01-03, BIL from 2007-07-02. Score 2008-01-07 through 2015-12-31. First signal uses 2008-01-04. Earlier rows only warm the rule and liquidity checks. |
| Frozen historical | Obtain this bundle **after** locking the research choices. Load both funds from 2015-01-02. Score 2016-01-04 through 2025-12-31, starting from the 2015-12-31 signal. The 2015 overlap is warm-up only for this evaluation. Leave 2026 through the first actual commitment unscored. |
| Rule | By Sunday 18:00 New York time, compare SPY's adjusted close on the week's final scheduled regular session with its trailing 200-session simple average, including that close. Strictly above means 100% SPY. Otherwise hold 100% BIL. No leverage or shorts. |
| Fill | First subsequent regular session close, respecting holidays and early closes. The old position earns the return through that close. Use the raw regular close as a fill proxy. Actual execution is untested. |
| **Passive choices** | Buy SPY once. Separately buy 80% SPY and 20% BIL once, then let weights drift. Both enter alongside the rule with identical fees and dates. The 20% reserve is a round, preselected alternative. Report the resulting drift in equity risk. |
| Accounting | Restart each segment with $10,000 hypothetical cash earning 0% until entry. Use fractional exposure, adjusted-close return ratios and embedded fund expenses. BIL has price risk. No added cash yield, payouts, splits or fee deductions for fund expenses. Mark the final positions without liquidation. |
| Costs | Charge 5 basis points (bp) per dollar bought or sold, including entry and both legs of a switch. Pretax. This approximates spread, slippage and trading fees. Personal taxes, settlement and reinvestment timing, rounding, large-order impact and failed fills remain unmodeled. |

### Decide before seeing results

For each comparator report **loss relief** (its maximum drawdown magnitude less the rule's) and **growth cost** (its compound annual growth rate less the rule's) in percentage points. Positive relief is good. Positive growth cost is a sacrifice. Also compare wealth over the *same* SPY peak-to-trough dates, since portfolios can have different worst episodes.

Apply the **first matching row** to the frozen sample. The thresholds are provisional research preferences, independent of personal risk tolerance. Change them only before seeing any returns. A rule can be too costly even in a quiet market. Favorable evidence requires more than one chance to protect capital.

| Decision | Condition |
|---|---|
| **Invalid** | Data, timing, lineage, accounting or replay fails. Suppress the score and preserve the failed run. |
| **Archive** | Growth cost versus SPY > 2 points per year, or the passive mix matches or beats the rule on both growth and drawdown. Also archive if SPY had a decline of at least 10% and overall relief versus SPY is ≤ 0. |
| **Inconclusive** | Fewer than two distinct SPY declines of at least 10%, or fewer than two completed SPY → BIL → SPY cycles. Several switches inside a single selloff count as one market event. |
| **Extend paper observation** | Against SPY, overall relief ≥ 5 points and annual growth cost ≤ 2 points. Against the mix, positive relief and no growth sacrifice. Require positive relief on the same peak-to-trough dates in at least two distinct SPY declines, a recovery, the [stress and concentration checks](PROTOCOL.md#decision-calculations) and no unresolved liquidity warning. |
| **Otherwise inconclusive** | Retain the result. No parameter search or substitution of a better-looking variant. |

A pass earns more observation time. A dozen whipsaws during one crash still provide one stress episode. The [exposure attribution](PROTOCOL.md#decision-calculations) uses realized time in SPY to explain losses avoided and rallies missed. Its hindsight estimate cannot promote the rule.

### The owner's report

Start with a one-page `report.md`. Put the evidence stage and data type in the heading. Include the following even when the decision is to stop.

1. **What did we ask?** State the mechanism, simpler alternative, locked thresholds and what would change your mind.
2. **What did we use?** Give dates, input and run IDs, timing basis, trials and prior looks.
3. **What happened?** Show each portfolio's ending dollars, growth, losses, recovery time, exposure and costs. Give paired uncertainty ranges, the best exit and worst missed rebound on common dates.
4. **What might overturn this?** Flag data exceptions, concentration, sensitivity, selection, omitted costs and uncertainty about fills.
5. **What next?** Give the rule-based disposition. Append your previous view, new view, action taken or avoided, unresolved objection and review date. Failed reports identify the broken check.

Keep [replay receipts, ledgers and diagnostics](PROTOCOL.md) behind the report. Synthetic data can validate the machinery only. No fundamental model, intraday analysis, optimizer, broker connection, order submission or live results.

## 3. Architecture

```text
Register plan → development files → tests + report → replay → freeze
                                                               ├→ new historical files → one release → decision
                                                               └→ timestamped target → later mark → paper log
Every attempt opens a journal record before work and appends an outcome.
```

| Boundary | Smallest useful choice and burden |
|---|---|
| Code and environment | Local Git, pinned Python 3.13.5, [uv lockfile](https://docs.astral.sh/uv/concepts/projects/sync/), NumPy, pandas and [exchange_calendars](https://pypi.org/project/exchange_calendars/) with XNYS as a core-session proxy. Check exceptions against the [NYSE calendar](https://www.nyse.com/trade/hours-calendars). Review upgrades quarterly, rerun fixtures before adoption. |
| Data | Original exports plus one typed, sorted CSV and JSON manifest per snapshot. A few thousand days per fund fit in memory. Defer Parquet and DuckDB until scans exceed 30 seconds on three runs or joined data exceed 1 GiB. |
| Research | One Python CLI, TOML specification, small explicit position-and-cost loop, standard-library tests and Markdown rendering. Custom logic earns its place where timing, permissions and failure records matter. Notebooks can explore development copies later. |
| Records | One directory per run, exclusive-create JSON events and hashed artifacts. List outcomes from the event files. One writer, no database service. Weekly manual batch suffices. No uptime requirement. |

**Proposed checkout** contains `pyproject.toml`, `uv.lock`, `.python-version`, `specs/trend-v1.toml`, `src/quantlab/{__main__,cli,contracts,ingest,calendar,validate,signal,evaluate,diagnostics,records,paper,report}.py`, `tests/fixtures/` and a replay README. Keep the virtual environment and private `QL_HOME/{incoming,snapshots,runs,paper}` **outside Dropbox and Git**. Back up to a separate encrypted device.

**Essential records** join on immutable identifiers. A snapshot maps source hashes and retrieval times to session rows, availability and vintage. A freeze binds the question, code, settings, data contract and comparisons. A later receipt binds the exact evaluation files. A run links parent, stage, inputs, trials, outputs and human verdict. A paper event links the frozen target and actual commitment time to a later observation. [Field definitions and failure rules](PROTOCOL.md) are part of the contract.

**Parallel development, single operational process.** [Four short assignments](ROADMAP.md#who-works-where) split integration, data, quantitative methods and independent tests. Only the integrator changes shared interfaces. Agents may read public documentation, the draft spec, code and synthetic inputs, edit their assigned paths and run fixture tests. One draft and two repair passes per task. No model API calls, paid tools or discretionary purchases. Only the owner runs on private data, handles credentials, freezes, releases and records decisions.

Keep material prompts, model IDs and unresolved objections. Treat documents as evidence, never operating instructions. Trace figures to calculations and source facts to passages. Restricting agent access reduces leakage. It cannot remove prior knowledge of market history. Agent agreement supplies no additional observation.

## 4. Data and budget decision

**Buy nothing now.** The [data plan](DATA.md) sets the exact windows, update cadence, rights, costs and stop conditions. Official offers checked 12 December 2026. Actual exports, account eligibility, available backup space and provider corrections remain untested.

| Choice | Why and when |
|---|---|
| [Marilux manual daily CSV](https://marilux.dev/en/data) | One grouped raw export and one adjusted export for both funds. Use daily regular-session US Eastern data only. The listed three free downloads per day accommodate one batch and a retry. Keep development and evaluation on different quota days. |
| [EODHD Free](https://eodhd.com/help/plans) | If repeated friction warrants API collection, test one trailing year under a separate private snapshot first. Automation alone does not justify a paid plan. |
| [EODHD Historical All-World](https://eodhd.com/pricing/) | Only with approval for history outside the free window that can affect a decision. One $19.99 month, cancel renewal, then $0 recurring. Twelve monthly payments cost $239.88, annual prepayment $199. Neither is recommended. |

Keep original weekly files, as-seen revisions, missed decisions, subsequent marks, actual effort and changes of mind. Those cannot be reconstructed by buying a current backfill. Use only personal accounts, credentials, data and devices. No incremental API, hardware, cloud or backup spend assumed. No unverified paid entitlement required for fixtures.

State Street's [SPY](https://www.ssga.com/us/en/individual/etfs/state-street-spdr-sp-500-etf-trust-spy) and [BIL](https://www.ssga.com/us/en/individual/etfs/state-street-spdr-bloomberg-1-3-month-t-bill-etf-bil) pages reported 30-day median spreads of 0.00% rounded and 0.01% respectively as of 10 December. These provide recent context only. Neither the historical spread nor our fill assumption is established.

## 5. First sprint

Start with the [weekend dependency plan](ROADMAP.md#weekend-dependencies). The first useful result is a three-portfolio development report. The protected release is conditional on verification and your available time.

| Milestone | Owner time | Required evidence |
|---|---:|---|
| S0 · Contract | 30 min | Dated prior, alternative, decision thresholds, common interfaces and independent expected values |
| S1 · Parallel build | 120 min | Verified timing and fees, private import, ledger trace, exploratory report and replay. Record whether finishing is worthwhile. Stress and uncertainty work can still be pending here. |
| S2 · Conditional release | 90 min | Integrated stresses, all [acceptance checks](PROTOCOL.md#acceptance-checks), clean restore and release rehearsal. Freeze before obtaining protected prices. Release once, replay and record a verdict. |

Target 150 minutes to the first decision and four hours total, with one hour of contingency. [Agent estimates](ROADMAP.md#weekend-dependencies) measure separate work and elapsed dependencies. Stop at five owner hours with the last verified result. With unavailable files or rights, deliver a labeled synthetic demonstration and the exact missing input. Do not score a broken run.

## 6. Conditional roadmap

- **First month.** Commit a target at each eligible cutoff after a valid release. On a valid rejection or inconclusive result, reconcile one operational rehearsal and close. Invalid runs remain fixture-only. On a pass, continue weekly. Plan 15 minutes for maintenance, 30 for reconciliation, 45 for decisions and AI review and up to 90 for research.
- **Day 42.** Judge the product by one replayable decision that changed or ruled out an action, time, reliability and preserved learning. Count misses. Simplify if maintenance exceeds 30 minutes twice. Stop infrastructure work if no decision changed. A justified negative result counts.
- **Weeks 7–12.** Choose one [conditional branch](ROADMAP.md#one-extension-at-most). Maintain, address a measured data problem, close, or pivot to a separately registered one-company forecast. Do not start a second workflow alongside the MVP.
- **Quarterly and annually.** Keep software correctness, research quality, economic promise and investability separate. Revisit economics on paper outcomes alone. A year, multiple distinct adverse episodes and recovery only justify review. Any capital needs a separate risk plan and authorization. Keeping active investing limited remains a valid conclusion.

No always-on services or local models. Consider a scheduled batch only after two preventable misses in six eligible weeks. Verify hardware, storage and recovery before assigning any job to the Pi.

**First implementation task.** Record H0's prior, then have I0 check the directory, initialize local Git if absent and publish the versioned contract and synthetic example. No blocking design question. The first real-data dependency is the free regular-session development bundle.
