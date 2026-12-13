# P7.3 · How persistent was the observed advantage?

The [stress dashboard](STRESS.md) compares the risk parity and minimum variance
paths to one selected control under the same costs and execution delay. The
inputs are synthetic. A positive gap means the candidate earned more than the
control. All returns in the Python report are fractions.

## Read the diagnostics

- **Mean daily excess** averages candidate minus control simple returns over
  the same 499 intervals. Each day gets equal weight. This is a daily rate,
  distinct from a difference in terminal wealth or annualized growth.
- **Period wins** count positive differences between the two compounded net
  holding-period returns. Each of the eight actual holding periods gets one
  vote, including the shorter final period. A tie within 1e-40 counts separately.
  These windows share a market path and overlapping training samples. The win
  count is descriptive.
- **Leave-one-out range** recomputes the daily mean after dropping each whole
  holding period in turn. It shows whether one period can change the sign.
  All other holdings and returns stay fixed. This sensitivity check neither
  refits allocations nor supplies a confidence interval.
- **Simultaneous interval** uses the [paired circular-block bootstrap](STATISTICAL_VALIDATION.md)
  with 4,999 draws, seed 54 and 21-session blocks. Both methods and the control
  use identical sampled days. The nominal 95% band accounts for the larger
  absolute mean error across the two methods.
- **Holm p-value** addresses a separate one-sided test of nonpositive mean
  daily excess. Both corrections cover only the two methods within one
  benchmark, cost and delay setting. Trying other settings, controls, block
  lengths or repeated analyses adds comparisons outside this family.
  A series with no measurable bootstrap variation gets neither band nor p-value.

The bootstrap preserves short runs of observations and assumes sufficiently
stable short-range dependence. It may miss longer cycles and refit risk. It
conditions on realized trades and costs without simulating new training data.
A few periods or a structural break can make the inference unreliable. This
exercise cannot authorize a market evaluation.

## Reproduce a comparison

```python
from quantlab.dashboard.builder import synthetic_dataset
from quantlab.dashboard.stress import COSTS
from quantlab.execution import execute
from quantlab.walk_confidence import walk_confidence
from quantlab.walk_forward import walk_forward

plan = walk_forward(synthetic_dataset())

def ledger(targets):
    return execute(plan.returns, targets, delay=2, **COSTS["base"])

report = walk_confidence(
    plan.sessions, ledger(plan.equal_targets),
    {"parity": ledger(plan.targets), "minimum": ledger(plan.minimum_targets)},
    sensitivity_blocks=(5, 42),
)
```

Use the full ordered close grid, including entry. Executions carry indices,
so the caller supplies the calendar and common source panel. The function
checks fill timing, costs, cash and implied price moves where held. It requires
at least two periods with returns, no pending targets and no final-close trade.
Each daily interval starts at pre-trade wealth and ends at the next pre-trade
wealth, using final net wealth for the last mark. Each fill's charges therefore
belong to its first return interval. The old mix earns the move into the next
fill. Delays change these boundaries without discarding any observations.

The report includes a digest of the normalized statistical inputs, variant
names, entry date and fill schedule. The seed, draws, block length and alpha
are listed separately. The dashboard computes the 5- and 42-session alternatives
on the same daily gaps. Each trial’s `sensitivity` object reports the alternate
joint bands and adjusted p-values. The primary comparison remains fixed at
21 sessions. The correction does not cover selection across block lengths.
The ledger checks reject inconsistent charges, trade amounts and fill timing
even when all portfolio paths contain the same mistake.
