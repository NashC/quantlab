# P21 · Paper observation rehearsal

This exercise checks whether the lab can reconstruct what was knowable when a monthly SPY/BIL decision was due. The prices, simulated clock and delivery failures are invented. Neither [P20](P20_ROBUSTNESS.md) rule has prospective approval. No broker, provider account, background schedule or live observation is involved.

## Run the exercise

Use the locked research environment. Choose a private directory outside Git. Each rule can use the same directory because the records are addressed by their content hashes.

```sh
umask 077
WORK="$(mktemp -d)"
rehearsal() { uv run --locked --offline python -IB -m quantlab explore observation "$@"; }
rehearsal rehearse --rule momentum --out "$WORK"
rehearsal rehearse --rule volatility --out "$WORK"
```

Open each printed HTML path locally. Keep the original result SHA-256 separately. Set `RESULT` to one of those digests. Use a permanent private directory instead of a temporary directory if you intend to keep the exercises.

```sh
rehearsal replay --sha256 "$RESULT" --out "$WORK"
rehearsal drill --sha256 "$RESULT" --out "$WORK"
```

Replay authenticates all three documents and rebuilds the page. The drill requires Restic on the local path. It creates a disposable encrypted repository with a fresh random password, backs up only the plan, deliveries and result, removes the staged inputs and restores with verification into empty storage. It recomputes every decision and ledger there. The proof includes a regenerated page hash for the current presentation code. The temporary vault and password are discarded. This tests recovery mechanics. A future live series would also need independent, retained backup and recovery evidence.

## Five checks

| Workstream | What to inspect |
|---|---|
| P21.1 · Frozen protocol | Six month ends from December 2024 through May 2025, followed by a final mark on June 30 and a review at 12:00 UTC on July 1. Only the original [momentum and volatility rules](P19_STRATEGIES.md) are available. The code publishes the plan and inputs before computing results. |
| P21.2 · Delivery timing | Each pair contains raw closes, cash and split terms for SPY and BIL. Reject pre-close receipts, including on shortened sessions. Keep the first publication. Flag any economically different revision, even after a later reversion. |
| P21.3 · Decisions | Use only evidence available by 08:00 New York time on the next XNYS session. Recompute each decision with future deliveries removed. Link each ticket to its evidence and predecessor. Missing evidence means hold. Pause after two consecutive misses or a visible correction. |
| P21.4 · Fill reconciliation | Simulate at the next close after the signal. Record both prices, turnover, costs, drift, cash and the passive account. Charge 5 bp on each traded dollar. SPY is capped at 80% at rebalance. Keep holdings on misses. Stop marks at the first missing close and retain unresolved orders. |
| P21.5 · Horizon review | Inspect the six decisions, exceptions, daily ledger and last verified date. Recover each exercise in isolation. A recovered unresolved case must remain unresolved. |

### Expected outcomes for each rule

| Delivery case | Orders | Missed | Paused | Review |
|---|---:|---:|---:|---|
| On schedule | 6 | 0 | 0 | All six fills reconcile over 122 closes. |
| Late delivery and correction | 3 | 1 | 2 | The January close arrives one second late. The correction to December first becomes visible after the April 1 cutoff. Earlier decisions remain intact. |
| Missing fill price | 3 | 2 | 1 | Two fills reconcile. March 3 stays pending and the ledger ends February 28 after 39 closes. |

The pending ticket is included in orders. The passive control starts on the first scheduled fill date. The strategy holds $10,000 in cash until entry. SPY and BIL distributions are reinvested on ex-date. Reconciliation time can be later than the receipt of a particular close when an earlier gap intervenes.

## Prospective boundary

A separate owner decision would need to identify a reason to observe a rule, its exact historical receipt, a new future start, feed and timing requirements, risk limits, pause rules, a review date and a recovery plan. The rehearsal accepts only the fixed examples. It cannot issue a prospective commitment, authorize trading or reopen the archived weekly trend experiment.
