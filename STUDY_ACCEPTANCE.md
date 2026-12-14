# What can these ETF prices support?

Use the [offline acceptance check](src/quantlab/study_acceptance.py) before deciding what to investigate or which inputs to submit for review. Choose the funds, dates and trading frequency first. The check replays the original sources and current action decisions. It never fills missing rows, approves a release, registers a study or scores a portfolio.

## Three levels of use

| Level | Evidence required | What the result permits |
|---|---|---|
| Exploratory | Within a single replayed source, every requested XNYS session has one positive raw close in order. Repeated price paths across symbols fail this screen. | Inspect coverage, price levels, disputed dates and possible explanations. Raw prices alone cannot establish investment returns. |
| Research-qualified | The exact [research qualification](RESEARCH_POLICY.md) passes, including provenance, action reconstruction and all sensitivity limits. | Submit that report for the owner's review of evidence and usage rights. The approved dataset and registered plan come later. |
| Production-qualified | A separate live-use review would need point-in-time availability, revision handling, execution data and operational controls. | This retrospective checker always returns `production.status=UNSUPPORTED`. |

`snapshot_tier` applies to the selected Marilux snapshot and research mandate only. If a fund is missing, the whole snapshot can be `BLOCKED` while `exploratory.snapshot.usable_symbols` still identifies individual paths worth investigating. The reference and optional staged inventory have separate raw screens. No source can fill another's gap. A research pass leaves both authorization fields false.

The research profile keeps the existing **1 bp** limit for buy and hold and **0.5 bp** for periodic rebalancing. Check the raw close, daily return, cumulative path, terminal return, maximum drawdown and annualized volatility independently. The report retains the qualification hash, every blocker and warning, signed sensitivity measures and the underlying input IDs. For buy and hold, a validated economic path also supports a conditional comparison of interim marks and reinvestment dates. Missing action terms leave that comparison unavailable.

## Replay a check

Choose a new private output file outside the checkout. The defaults cover SPY, IEF and BIL from May 30, 2007 through December 11, 2026, with no rebalancing. For other core ETFs, supply `--symbols`, `--start`, `--through` and `--profile`.

```sh
umask 077
uv run --locked --offline python -B -m quantlab.study_acceptance \
  --home "$QL_HOME" --snapshot "$MARILUX_SHA256" --reference "$EODHD_SHA256" \
  --events "$ISSUERS" > "$PRIVATE_DIR/acceptance.json"
```

Repeat `--reference` for separate captures or replace it with `--warehouse-pin "$PIN_FILE"` to replay a [screened reference selection](P13_WAREHOUSE.md). The selected scope and profile must match the pin. The optional `--reference-splits` allows the existing research check to use a complete, clean reference split ledger where issuer coverage is short. The original [Treasury protocol](PORTFOLIO_STUDY.md) keeps its own evidence requirements.

For the exact three-fund buy-and-hold window the check also reports `treasury_preflight` using the same snapshot and issuer evidence. A successful snapshot preflight still needs separate [data approval and registration](MARKET_STUDY.md). Use [Treasury readiness](P13_STUDY.md) for the synthetic rehearsal and checks on an approved release or registration.

Exit 0 means the requested snapshot data checks passed. Exit 2 with JSON means one of the data checks blocked or a staged comparison was requested. Errors without JSON leave the assessment unavailable. Treat every report as private.

## Does the price disagreement matter for this question?

Use `--paired-inventory` to inspect one raw and adjusted three-fund ZIP pair without importing it. Add the separate dividend inventory to replay the [price uncertainty calculation](CLOSE_UNCERTAINTY.md). The latter requires the default Treasury scope, a single direct EODHD reference and the split option. The staged comparison always remains unqualified.

```sh
uv run --locked --offline python -B -m quantlab.study_acceptance \
  --home "$QL_HOME" --snapshot "$MARILUX_SHA256" --reference "$EODHD_SHA256" \
  --events "$ISSUERS" --reference-splits --inventory "$MARILUX_INVENTORY_SHA256" \
  --paired-inventory "$NEW_PRICE_INVENTORY" > "$PRIVATE_DIR/staged-acceptance.json"
```

The staged screen uses the 1 bp buy-and-hold limit as a diagnostic budget. It tests **relative ending wealth** and **absolute change in drawdown** separately, holding issuer cash and split terms fixed. These upper bounds have different denominators from the formal cumulative-return sensitivity. They cannot override that check.

| December 13 paired diagnostic | Upper bound | Interpretation |
|---|---:|---|
| Ending value | 0.222868 bp | Within budget for price choice alone under ex-date reinvestment. |
| Maximum drawdown | 115.390931 bp | Inconclusive. The ceiling cannot establish the actual difference. |

The two ZIPs cover all 4,917 sessions for each fund. Five of 268 disputed prices are on reinvestment dates. The [cash check](P13_ACTIONS.md) remains essential. On the EODHD price path, including the September 4, 2007 IEF distribution increases ending wealth by **39.880694 bp** relative to omission. This exposure lies outside the price-only bound.

For each fund held separately the [tighter drawdown check](CLOSE_UNCERTAINTY.md#tighter-drawdown-check-for-one-fund) bounds the change at 0.000000 bp over these sessions, with the same action assumptions. This result does not extend to mixed portfolios.

The original snapshot lacks the requested IEF path and reviewed retrieval receipts. It remains blocked, and the proposed Treasury study requires drawdown as well as growth. Prioritize receipt and action evidence, then revisit the disputed marks that can affect drawdown.

## Separate amount discrepancies from absent cash

The schema 2 report distinguishes three questions for the staged Treasury comparison. Are the dates present, do the cash amounts match and how much could amount differences change ending wealth? The [cash calculation](CLOSE_UNCERTAINTY.md#cash-amounts-and-split-evidence) holds the EODHD price path fixed. The bounds below include only dates common to the relevant cash file and the issuer.

| Fund | Issuer dates | EODHD amount differences / compared | EODHD bound, bp | Staged amount differences / compared | Staged bound, bp |
|---|---:|---:|---:|---:|---:|
| BIL | 129 | 117 / 129 | 0.048200 | 4 / 129 | 0.008629 |
| IEF | 235 | 209 / 235 | 0.058106 | 8 / 234 | 0.002020 |
| SPY | 78 | 40 / 78 | 0.002936 | 7 / 78 | 0.001166 |

IEF's missing September 4, 2007 payment is **excluded** from the 0.002020 bp figure. Its 39.880694 bp omission scenario deserves priority over the small differences on matched dates. The staged report includes the unverified split intervals in the supplied issuer folder. Separate supplemental evidence still requires review. None of these bounds establishes a verified return series or changes the study gate.
