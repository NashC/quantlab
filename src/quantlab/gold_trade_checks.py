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
