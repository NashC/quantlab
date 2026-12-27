"""Retrospective review flags. These never alter selections or authorize trades."""
from collections import Counter
from math import isfinite

LIMITS = dict(daily=.20, quarter=.50, annual_gain=1., annual_loss=.50, basis=.001)


def screen(key, start, stop, days, route, factor, tape, cash, fixes, inventory, adjusted):
    flags = set()
    if inventory is None:
        flags.add("action inventory unavailable")
    else:
        dates = Counter()
        for day, kind, n, amount, wrong in inventory.get(key, ()):
            if day is None:
                flags.add("undated action")
                continue
            if not days[start] < day <= days[stop]:
                continue
            dates[day] += 1
            if kind == "split":
                flags.add("split review")
            elif (kind != "cash" or wrong is not False or amount is None
                  or not isfinite(amount) or amount <= 0):
                flags.add("invalid cash terms")
            if n != 1 or dates[day] > 1:
                flags.add("multiple actions")
            if day not in days[start+1:stop+1]:
                flags.add("off-session action")
    bars = tape[key]
    for i in range(start+1,stop+1):
        change = bars[i][0] if i in bars else cash.get((key,i),fixes.get((key,i)))
        if change is not None and abs(change) >= LIMITS["daily"]:
            flags.add("extreme daily return")
    if factor is not None:
        if abs(factor-1) >= LIMITS["quarter"]:
            flags.add("extreme holding return")
        if inventory is not None:
            left, right = adjusted.get((key,start)), adjusted.get((key,stop))
            if not left or not right:
                flags.add("missing adjusted close")
            elif abs(right/left/factor-1) > LIMITS["basis"]:
                flags.add("adjusted return mismatch")
    return sorted(flags)


def review(account, flags):
    reasons = {f for interval in flags for f in interval["flags"]}
    if "nav" in account:
        if account["nav"] >= 1+LIMITS["annual_gain"] or account["nav"] <= 1-LIMITS["annual_loss"]:
            reasons.add("extreme annual return")
        if any(abs(r["net_return"]) >= LIMITS["quarter"] for r in account["path"]):
            reasons.add("extreme portfolio quarter")
    account["review"] = sorted(reasons)
    account["status"] = "blocked" if "block" in account else "review" if reasons else "screened"
