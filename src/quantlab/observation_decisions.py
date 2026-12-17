"""P21 rehearsal tickets from paired observations visible at each fixed monthly cutoff."""

from datetime import UTC, date, datetime, time
from decimal import Decimal

from quantlab import observation_inputs, strategy_rules
from quantlab.calendar import NEW_YORK
from quantlab.explore import sessions_for
from quantlab.historian import require


def cutoff_utc(fill_date):
    morning = datetime.combine(date.fromisoformat(fill_date), time(8), NEW_YORK)
    return morning.astimezone(UTC).isoformat()


def schedule(rule, sessions):
    """Include every month end with enough history and a following close in range."""
    require(isinstance(rule, str) and rule in strategy_rules.LOOKBACK, "Unknown SPY strategy rule")
    require(isinstance(sessions, list) and len(sessions) >= 2 and all(isinstance(d, str) for d in sessions),
            "Expected a list of XNYS session dates")
    first, last = date.fromisoformat(sessions[0]), date.fromisoformat(sessions[-1])
    require(sessions == sessions_for(first, last), "Expected consecutive XNYS sessions")
    periods = strategy_rules.LOOKBACK[rule]
    slots = []
    for i in range(periods, len(sessions) - 1):
        signal, fill = sessions[i], sessions[i + 1]
        if signal[:7] != fill[:7]:
            slots.append(dict(window_start=sessions[i - periods], signal_date=signal,
                              cutoff_utc=cutoff_utc(fill), fill_date=fill))
    require(slots, "No monthly signal with sufficient warm-up and a next-session fill")
    return slots


def decisions(plan, index, as_of_utc):
    """Replay elapsed slots at their own cutoffs. Only ORDER supplies a simulated target."""
    observation_inputs.utc(as_of_utc)
    rule, days = plan["rule"], plan["sessions"]
    slots = schedule(rule, days)
    require(plan["slots"] == slots, "Frozen monthly decision schedule changed")

    tickets = []
    misses = 0
    pause = None
    for slot in slots:
        cutoff = slot["cutoff_utc"]
        if cutoff > as_of_utc:
            break
        # Check the whole history, including gaps or corrections outside the trailing window.
        history = days[:days.index(slot["signal_date"]) + 1]
        evidence = observation_inputs.snapshot(index, history, cutoff)
        ticket = dict(slot, spy_weight=None, statistic=None, evidence_sha256=evidence["evidence_sha256"],
                      missing=evidence["missing"], revisions=evidence["revisions"])
        if not pause and ticket["revisions"]:
            pause = "Revised input detected. Further simulated orders are paused."
        if pause:
            ticket.update(status="PAUSED", reason=pause)
        elif ticket["missing"]:
            misses += 1
            ticket.update(status="MISSED", reason="Incomplete paired history at cutoff. Hold current positions.")
            if misses == 2:
                pause = "Two consecutive decisions missed. Further simulated orders are paused."
        else:
            misses = 0
            rows = observation_inputs.panel(evidence["rows"], history)["SPY"]
            levels = tuple(Decimal(row["total_index"]) for row in rows[-(strategy_rules.LOOKBACK[rule] + 1):])
            statistic, weight = strategy_rules.signal(rule, levels)
            ticket.update(status="ORDER", reason="Simulated target for the next session close.",
                          statistic=str(statistic), spy_weight=str(weight))
        tickets.append(ticket)
    return tickets
