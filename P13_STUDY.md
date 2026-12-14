# P13.5 · Treasury study readiness

**December 13, 2026.** The [P11 paired snapshot and issuer evidence](P11_EVIDENCE.md) still fail qualification for SPY, IEF and BIL. The paired history lacks IEF and verified original completion times. Approval and registration remain pending. The separate EODHD archive can support investigations. The [Treasury protocol](PORTFOLIO_STUDY.md) requires one approved paired Marilux release for all three funds. No historical portfolio was scored.

## Rehearse the full study

Run this offline from the checkout. The synthetic mode takes no market inputs and does not access the private journal. Its output is a single JSON object on standard output.

```sh
uv run --locked --offline python -B -m quantlab.treasury_readiness --rehearsal-only
```

The rehearsal covers May 30, 2007 through December 11, 2026. Invented prices include repeated highs and lows, a share-unit change and synchronized equity and bond declines. The calculation uses the production portfolio code, eight ledger exports, dashboard, diagnostics, decision and independent net-return checks. Nothing is published to the study archive. The full comparison fingerprint includes the dashboard and each serialized ledger digest.

A separate calculation uses integer holdings in fifths and exact ratios of synthetic price levels. It checks the following quantities before reporting success.

- All 39,336 closing balances across four portfolios, two entry costs and 4,917 sessions per ledger. The test also checks fees, turnover, closing weights, ending wealth and annual growth.
- Maximum losses, the latest repeated peak, the first equal trough and the first recovery. The 32 common-window comparisons include the SPY decline and all three named stress intervals at both costs.
- All 24 crisis cases across the three named periods. Each case checks the individual ETFs’ contributions to both the full-period return and the peak-to-trough loss. Recovery checks follow the invented path beyond each window and measure elapsed sessions and calendar days. Short demos retain the single example window.
- All 37,320 rolling 252-interval comparisons, summarized by wins, ties, losses, win rate, medians, worst returns and dates, including excess returns against passive 80/20.
- Both primary decision inputs and the outcome from the written 5 and 1 percentage point thresholds. The independent arithmetic allows a tolerance of 1e−43 times the larger of one and the absolute expected value. The production threshold tests use unrounded values.

The only example outcome lives under `rehearsal.example_decision`. It describes the invented path. It provides no evidence for choosing a portfolio.

## Add a private preflight

Use the same locked environment and original evidence as the [study registration](MARKET_STUDY.md). Choose one full snapshot, release or registration ID explicitly. Keep the report private because it contains input IDs and findings.

```sh
export QL_HOME="$HOME/.quantlab"
uv run --locked --offline python -B -m quantlab.treasury_readiness \
  --snapshot "$MARILUX_SHA256" --events "$ISSUERS"
```

Replace `--snapshot` with `--release` or `--registration` as the study advances. After the rehearsal, the command checks the selected lineage without calculating historical performance. Read `next_step`, `preflight.checks`, `preflight.issues` and each fund's evidence gaps. A changing checkout, environment or protocol invalidates the check. A verified registration on a dirty checkout remains blocked.

| Status | Exit | Meaning |
|---|---:|---|
| SYNTHETIC_ONLY | 0 | Invented data passed. Private eligibility was not checked. |
| BLOCKED | 2 | Investigate qualification findings or repeat on a clean checkout. |
| AWAITING_APPROVAL | 2 | Review the exact qualification and seek the owner's release decision. |
| AWAITING_REGISTRATION | 2 | Review and date the owner's study record or verify an existing registration. |
| READY_FOR_OWNER_REVIEW | 0 | The selected registration passed replay on a clean checkout. The owner can decide whether to request execution. |

A processing failure exits 1 and withholds the report. Invalid arguments exit 2 with usage text. Every report has `research_authorized=false` and `historical_decision=null`. Only a separate [execution and confirmation](P10_COMMAND_CENTER.md#decision-workflow) can produce a verified historical decision. Review outstanding [source disagreements](P11_EVIDENCE.md) before proceeding.
