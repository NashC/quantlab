# US momentum attribution and listing sensitivity

Run from the same private frozen source and Python environment used in ROLLING_UNIVERSE.md.
The three saved momentum run IDs are pinned in universe_attribution.py. Retain the
original matrices, runs, catalog, four-window audit, data checkpoint and revision.

```sh
umask 077
set -C
PYTHONPATH=src python -B -m quantlab.universe_attribution "$FOLDER" "$PRIVATE/attrition.json" \
  "$PRIVATE/attribution.sqlite" > "$PRIVATE/attribution.json"
```

Use new private paths, verify exit status and check the SQLite SHA-256 in the JSON.
No changes to the trading engine or the saved receipts are needed.

## Reading the output

Scenario names give start year, minimum trailing mean dollar volume and selection
policy. All end in December 2025. All use top 20 monthly, 252 return observations,
equal weights and 5 bp one-way cost. Both momentum and 63-session liquidity exclude
the fill bar. The fixed controls use 1,163 names for 2021 and the saved common
329 for 2016 and 2011. Only the 2021 zero-threshold fixed and 2016 and 2011
million-dollar fixed cases are original receipts. All other cases are reruns.
Every saved case must reproduce its original receipt and account metrics.

- Original reproduces the prior rolling comparison. Avoid additionally excludes
  pending exits known by the prior session in the original register.
- Venue adds the documented closure and delisting notice screens, requires the
  reviewed trusts to have reached exchange trading by the signal, and restarts
  price history across reviewed product replacements. Reset also requires a full
  signal window since exchange listing for the reviewed crypto conversions.
  OBTC and ZCSH have no accepted exchange start in the study. These corrections
  are retrospective and incomplete. The Credit Suisse notice screens by ticker
  because the archive and notice identifiers disagree. It assigns no proceeds.
- Up to two missing interior marks can be crossed only on action-free intervals
  with agreeing endpoint price ratios. Entry failures remain in cash. An unresolved
  held exit stops the run. Rebalance drawdown excludes intramonth extremes.
- Selections contains target ranks, including any unfilled slots. Outcomes covers
  the 187 original early endings. New outcomes are audit evidence only. An issuer
  distribution rate may include amounts also captured as dividends. Do not stack
  it with a vendor payment. Scheduled dates are not proof of final proceeds.
  Global X dates are approximate liquidation targets. Conflicting identifiers
  or dates stay open. Sources are stored with each record.

## Exact reconciliation

Attribution compares the original 2021 fixed and rolling runs without a liquidity
floor. Each row is a holding interval starting at the fill. Dollar gains and
negative fees are divided by pre-trade wealth. The difference of each component
is multiplied by the divided difference of log at the two monthly gross returns.
Summing gives the log wealth ratio. Divide by elapsed years and apply the inverse
log slope at annualized growth factors to express every contribution in CAGR
percentage points. Positive favors fixed. Each breakdown sums independently to
the same gap. Grouped returns use entry year, not calendar year-end marks.
First usable year is the first valid bar in this archive, not legal inception.
Asset and leverage classifications describe the snapshot and can change over time.
Contributions explain realized positions, not the causal effect of deleting a name.

The source is a later vintage and can miss dead products or backfill aliases.
Venue coverage is partial. These are research diagnostics and do not certify
point-in-time availability, tradability or pure survivorship bias.
