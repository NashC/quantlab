"""Invented workspace examples. No archive, owner records or external services."""

from datetime import date
from decimal import Decimal, localcontext

from quantlab import market_study, research_engine, research_workflow, study_registration
from quantlab.calendar import xnys
from quantlab.codec import digest, json_bytes
from quantlab.study_bridge import _card, q2_config


def _id(label):
    return digest(("invented/" + label).encode())


def example(question, status, *, result=None, window=None):
    pins = {}
    issues = []
    if status != "MISSING":
        pins.update(snapshot=_id("prices"), review=_id("review"), qualification=_id(question))
    if status == "BLOCKED":
        issues.append(("IEF" if question == "Q1" else "BIL") + " · Missing independent split evidence")
    if status not in ("MISSING", "BLOCKED", "OWNER_REVIEW"):
        pins["release"] = _id(question + "/release")
        if status != "APPROVED":
            pins["registration"] = _id(question + "/registration")
    if status == "REPLAY_FAILED":
        pins["study"] = _id("failed")
        issues.append("Saved ledger differs from replay")
    if result is not None:
        pins["study"] = digest(json_bytes(result))
    return _card(question, status, pins=pins, revision="synthetic", synthetic=True,
                 issues=issues, result=result, window=window)


def mixed():
    return [example("Q1", "BLOCKED"), example("Q2", "OWNER_REVIEW")]


def _panel(changed):
    # The first decline includes a $1 ex-date payment and a 2-for-1 split.
    first, last = date(2024, 1, 2), date(2024, 12, 31)
    dates = [d.date().isoformat() for d in xnys(first, last).sessions_in_range(first, last)]
    panel = {}
    for symbol, closes in (("BIL", ["100"] * 4), ("SPY", ["100", "44", "48", "52" if not changed else "49"])):
        closes.extend([closes[-1]] * (len(dates) - len(closes)))
        rows = panel[symbol] = []
        index = Decimal(1)
        with localcontext(prec=65):
            for i, (day, close) in enumerate(zip(dates, closes, strict=True)):
                event = symbol == "SPY" and i == 1
                cash, split = ("1", "2") if event else ("0", "1")
                if i:
                    growth = Decimal(split) * (Decimal(close) + Decimal(cash)) / Decimal(closes[i-1])
                    index *= growth
                rows.append(dict(date=day, close=close, total_index=str(index), cash=cash if i else None,
                                 split=split if i else None, total_return=str(growth - 1) if i else None))
    return panel


def completed(question, *, disagreement=False):
    pins = example(question, "REGISTERED")["pins"]
    if question == "Q1":
        from quantlab.dashboard.builder import synthetic_dataset

        dataset = synthetic_dataset()
        window = dataset.bars[0].session.isoformat(), dataset.bars[-1].session.isoformat()
        terms = dict(study_registration.protocol(), first_session=window[0], last_session=window[1],
                     registration_sha256=pins["registration"])
        files, results, decision = market_study._comparison(dataset, terms, {})
        result = dict(registration_sha256=pins["registration"], release=dict(release_sha256=pins["release"]),
                      results=results, decision=decision, dashboard_sha256=digest(files["dashboard"]))
        status = "COMPLETE"
    else:
        window = "2024-01-02", "2024-12-31"
        main, other = (research_engine.simulate(_panel(flag), q2_config()) for flag in (False, disagreement))
        impact = research_workflow._impact(main, other, "0.5", "10000")
        status = "REVIEW" if any(item["review"] for item in impact.values()) else "COMPLETE"
        result = dict(registration_sha256=pins["registration"], dataset_sha256=pins["release"],
                      status=status, summary=main["summary"], reference=other["summary"], sensitivity=impact,
                      ledgers={path + "/" + name: row["ledger_sha256"]
                               for path, output in (("primary", main), ("reference", other))
                               for name, row in output["summary"].items()})
    return example(question, status, window=window, result=result)
