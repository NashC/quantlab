"""Closed P21 fixture protocol. No live clock, activation switch or broker capability."""

from datetime import UTC, date, datetime, timedelta

from quantlab import strategy_rules
from quantlab.calendar import xnys
from quantlab.historian import require

CASES = ("routine", "revision", "outage")
FIRST = "2024-12-31"
THROUGH = "2025-06-30"
REVIEW = "2025-07-01T12:00:00+00:00"


def policy(rule):
    """Bind six past XNYS opportunities and the minimum trailing history."""
    from quantlab.observation_decisions import schedule

    require(isinstance(rule, str) and rule in strategy_rules.LOOKBACK, "Unknown rehearsal rule")
    calendar = xnys(date(2023, 1, 1), date.fromisoformat(THROUGH))
    sessions = [stamp.date().isoformat() for stamp in calendar.sessions_in_range("2023-01-03", THROUGH)]
    lookback = strategy_rules.LOOKBACK[rule]
    sessions = sessions[sessions.index(FIRST) - lookback:]
    slots = schedule(rule, sessions)
    require(len(slots) == 6 and slots[0]["signal_date"] == FIRST
            and slots[-1]["signal_date"] == "2025-05-30", "Rehearsal calendar changed")
    return dict(schema=1, mode="SYNTHETIC_REHEARSAL", rule=rule, lookback=lookback, sessions=sessions,
                slots=slots, through=THROUGH, review_utc=REVIEW, cases=list(CASES),
                starting_cash_usd="10000", spy_cap="0.8", residual="BIL", fee_bp="5",
                benchmark="buy_and_hold_80_SPY_20_BIL", execution="next_session_close",
                missing="hold", pause_after_misses=2, revision="retain_first_and_pause",
                research_authorized=False, prospective_approved=False, trading_enabled=False)


def _price(mills):
    return f"{mills // 1000}.{mills % 1000:03d}"


def deliveries(plan, case):
    """Invented paired closes. Overlapping dates have the same prices for both rules."""
    require(case in CASES, "Unknown delivery exercise")
    slots = plan["slots"]
    days = plan["sessions"]
    pivot = days.index(FIRST)
    # Use an exchange calendar rather than assuming that every session ends at 16:00.
    calendar = xnys(date.fromisoformat(days[0]), date.fromisoformat(days[-1]))
    result = []
    for n, day in enumerate(days):
        if case == "outage" and day == slots[2]["fill_date"]:
            continue
        at = calendar.session_close(day).to_pydatetime().astimezone(UTC) + timedelta(minutes=45)
        if case == "revision" and day == slots[1]["signal_date"]:
            at = datetime.fromisoformat(slots[1]["cutoff_utc"]) + timedelta(seconds=1)
        i = n - pivot
        # Integer cents keep the fixture independent of platform math libraries.
        price = (32000 + i * 6 + (i * 337 % 1237)) if i < 55 else (27200 + i * 3 + (i * 337 % 1237))
        spy = dict(close=_price(price * (5 if i >= 80 else 10)),
                   split="2" if i == 80 else "1", cash="0.50" if i == 42 else "0")
        bil = dict(close=_price((9100 + i % 21) * 10), split="1", cash="0.21" if i % 21 == 0 else "0")
        result.append(dict(date=day, received_utc=at.isoformat(), SPY=spy, BIL=bil))
        if case == "revision" and day == slots[0]["signal_date"]:
            corrected = datetime.fromisoformat(slots[3]["cutoff_utc"]) + timedelta(seconds=1)
            result.append(dict(date=day, received_utc=corrected.isoformat(),
                               SPY=dict(spy, close="318.19"), BIL=bil))
    return sorted(result, key=lambda r: r["received_utc"])
