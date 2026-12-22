# Study-specific research grades

[Research grades](src/quantlab/research_grades.py) answer which evidence is worth submitting for review. The report applies only to its precise symbols, dates, captures, issuer documents, action decisions and profile. It keeps the original [strict qualification](RESEARCH_POLICY.md) digest, sensitivity diagnostics, warnings and blockers. All grades leave research and production authorization false.

| Grade | Evidence | Next step |
|---|---|---|
| A | The current strict qualification passes | Submit the strict report for owner review |
| B | Only specified sensitivity tests fail and conservative bounds fit a narrower buy-and-hold mandate | Review the proposed policy and discrepancies before considering a separate approval process |
| C | Complete, distinct primary raw prices remain usable for inspection | Investigate missing evidence or excessive sensitivity |
| D | Primary prices are missing, invalid, duplicated across instruments or fail the initial integrity screen | Quarantine the affected scope and recover the original observations |

A joint grade covers the requested panel. A missing fund can leave others at C even if they would qualify in separate runs. Rerun with one symbol to evaluate that fund alone. A one-source screen can yield only C or D. Corrupt snapshots or unreadable evidence can fail replay entirely, leaving the grade unavailable.

The schema 2 report separates each fund’s evidence failures and identity conflicts from its raw and reference coverage. A repeated history detected against another symbol in the delivery quarantines the affected fund even in a single-symbol replay. `grade_b_exceptions` lists the metric, signed gap and original message for each sensitivity exception considered by the proposed policy. Other blockers and the original strict result stay visible.

## Proposed Grade B version 1

The proposal covers ending wealth and maximum drawdown for an unlevered buy-and-hold position with fractional shares and ex-date reinvestment. Use a single fund with no entry fee, or the exact [Treasury comparison](PORTFOLIO_STUDY.md) with both 5 and 15 bp entry fees. The latter requires each constituent and all four specified mixes to pass their bounds. A different multi-fund mandate needs its own specification.

Keep all provenance, identity, session, adjustment and action requirements. Preserve the strict 1 bp tests on terminal index difference and maximum drawdown. Only the reproduced raw close, worst daily return, worst cumulative path and annualized volatility exceptions can be set aside for this narrower question. Every other blocker remains, including unknown or duplicate findings. The strict result remains blocked. Price disagreements, direction flips and sensitivity estimates stay visible for review.

| Additional bound | Proposed maximum |
|---|---:|
| Terminal wealth spread relative to the lower estimate | 1 bp |
| Change in maximum drawdown magnitude | 1 bp |
| Largest relative wealth spread at any close | 100 bp |

The first two limits reuse the buy-and-hold tolerance for the outcomes of interest. The 1% interim guard is a proposed engineering limit to flag large temporary dislocations. These choices require owner review. A bound above a limit is inconclusive about the actual error. No relaxation applies to rebalancing, trading signals, volatility, stress windows, rolling returns, recovery dates or live deployment. Neither Grade B nor its proposed limits change [Treasury registration](MARKET_STUDY.md) or the existing release gate.

### How the bounds work

Allow either feed's raw close separately for every instrument and session. Hold cash payments and split ratios fixed across these choices. At entry, the higher price buys fewer shares. At each subsequent close, apply splits to both share-count extremes. Value the smaller holding at the lower price plus cash and the larger at the higher price plus cash. Reinvestment at the higher quote buys fewer new shares, so the price order reverses for the share-count update. Sum each side using the initial weights.

For an upper bound on the loss, compare today's lowest possible value with the highest previous upper mark. For the lower bound, compare today's highest possible value with the highest previous lower mark. Include pre-entry cash as the initial peak. Clip losses at zero and take each side's maximum over time. Their difference bounds the range of possible maximum drawdowns. The two extremes can come from incompatible price choices, making the bound conservative. Arithmetic uses fractions until upward rounding to a millionth of a basis point. The calculation exposes spreads only and cannot resolve missing distributions or uncertain splits.

## Offline replay

Use the original paired snapshot, a contributing EODHD reference and issuer evidence. Choose a fresh private output file outside the checkout.

```sh
umask 077
uv run --locked --offline python -B -m quantlab.research_grades \
  --home "$QL_HOME" --events "$ISSUERS" --snapshot "$MARILUX_SHA256" \
  --reference "$EODHD_SHA256" --reference-splits --treasury > "$PRIVATE_DIR/grades.json"
```

For a single fund replace `--treasury` with `--symbols SPY --start 2007-05-30 --through 2026-12-11`. Repeat `--reference` for multiple contributing captures. The optional `--reference-splits` follows the existing [acceptance rules](STUDY_ACCEPTANCE.md). Exit 0 identifies Grade A, 2 means the strict check remains blocked, and 1 indicates an unavailable replay.

The December 13 review of the retained three-fund snapshot returned **D**. IEF is missing in that snapshot. BIL and SPY retain grade C within the panel. The 60 strict blockers remain. The separate staged pair cannot substitute for a qualified capture.
