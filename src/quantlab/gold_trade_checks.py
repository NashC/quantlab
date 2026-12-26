"""Summarize frozen dividend checks for the strategy builder."""
import json
from collections import Counter

from quantlab.gold_event_expansion import BASE, require
from quantlab.gold_event_readiness import lookup
from quantlab.gold_lab import checked
from quantlab.gold_quarter_dividends import PRIOR

REPORTS = {
    "cash-progress": "4333f529db6a4a02004fbad0885d257733818fb3be32182a57aac5796a94898c",
    "cash-progress-2": "f4886c6d43ca911fdea9621796b4381dcdcbe9eefc4e2ea045b15a6317bcca1b",
    "cash-progress-3": "be23a805d299ef53766294c4c14cae9c29349b3df2afbb2fa84dff830e951978",
}


def trade_checks(folder):
    def read(name, digest):
        path = folder / (name + ".json")
        checked(path, digest)
        return json.loads(path.read_bytes())

    original = read("readiness", BASE)["dividends"]
    rows = {lookup(row): row for row in original}
    require(len(rows) == len(original))
    updates = read("expansion", PRIOR)["dividends"]["matched"]
    for name, digest in REPORTS.items():
        report = read(name, digest)
        require(report["execution_authorized"] is False)
        updates.extend(report["added"])
    for update in updates:
        row = rows[lookup(update)]
        require(row["check"] == "needs independent source")
        row["check"] = update["check"]
    require(Counter(x["check"] for x in original) == report["cumulative"])
    return sorted([[x["day"], x["code"], x["id"], x["check"]] for x in original
                   if x["trade_required"]])

TRADE_REFERENCES = "1e434b41385a96be5033915691c9bdc3be697addf7d4b55346df8f561cac8610"


def reconcile(folder, data):
    from decimal import Decimal, ROUND_HALF_UP

    path = folder / "trade-references-v2.json"
    checked(path, TRADE_REFERENCES)
    references = json.loads(path.read_bytes())
    refs = {(x["day"], x["symbol"]): x for x in references}
    require(len(refs) == len(references))
    require(data["tradeChecks"] == trade_checks(folder))
    archived = {lookup(x): x for x in json.loads((folder / "readiness.json").read_bytes())["dividends"]}
    cases = []
    for day, code, key, status in data["tradeChecks"]:
        if status == "exact amount":
            continue
        require((day, code) in refs)
        ref = refs.pop((day, code))
        row = archived[key, code, day]
        amount, reference = Decimal(str(row["amount"])), Decimal(ref["amount"])
        require(day <= "2020-12-31" and amount > 0 and reference > 0)
        if "other" in ref and Decimal(ref["other"]) != reference:
            check = "Conflicting sources"
        elif amount == reference:
            check = "Exact dated amount"
        elif reference.quantize(amount, rounding=ROUND_HALF_UP) == amount:
            check = "Rounded archive"
        else:
            check = "Amount mismatch"
        hits = []
        for i, quarter in enumerate(data["quarters"]):
            if quarter["days"][0] != day:
                continue
            for index, role in [(i, "target"), (i-1, "outgoing")]:
                if index < 0:
                    continue
                for rule, picks in data["quarters"][index]["picks"].items():
                    for rank, (listing, ticker) in enumerate(picks, 1):
                        if listing == key:
                            require(ticker == code)
                            hits.append(f"{role} {rule} #{rank}")
        cases.append(dict(ref, listing=key, archived=str(amount), status=check,
                          previous=status, overlaps=hits, execution_authorized=False))
    require(not refs)
    return cases
