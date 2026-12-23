"""Small, read-only drill-down for an ETF panel already opened by Studio."""
from collections import Counter
from contextlib import ExitStack
from time import perf_counter

from quantlab import local_history
from quantlab.historian import require


class Reader:
    def __init__(self):
        self.stack = ExitStack()
        self.key = self.query = None

    def close(self):
        self.key = self.query = None
        self.stack.close()

    def inspect(self, packet, request):
        require(set(request) == {"action", "matrix", "symbols", "start", "end"},
                "Unexpected history parameters")
        symbols = request["symbols"]
        require(type(symbols) is list and 1 <= len(symbols) <= 12
                and all(type(s) is str for s in symbols)
                and len(set(symbols)) == len(symbols), "Choose 1 to 12 distinct ETFs")
        eligible = {r["code"] for r in packet["instruments"] if r["grade"] == "C"}
        require(set(symbols) <= eligible.intersection(packet["symbols"]), "Choose eligible ETFs")
        first, last = request["start"], request["end"]
        from quantlab.rotation_dates import entry
        require(type(first) is str and type(last) is str and first in packet["days"]
                and last in packet["days"] and entry(packet["window"]) <= first < last,
                "Choose ordered trading dates within the selected period")
        cp = packet["source"]["checkpoint"]
        require(cp["vintage"] == "2026-12-13" and cp["responses"] == packet["publication"]["responses"],
                "Wrong archive vintage or receipt count")
        pin = cp["responses"], cp["receipt_lineage_sha256"]
        codes = tuple(sorted(symbols))
        key = (pin, codes)
        started = perf_counter()
        reused = self.key == key
        if not reused:
            self.close()
            self.query = self.stack.enter_context(local_history.session(codes, checkpoint=pin))
            self.key = key
        data = self.query(first, last)
        require(data["checkpoint"] == pin, "Different receipt history")
        coverage = local_history.coverage(data)
        dividends = Counter(row[0] for row in data["dividends"])
        splits = Counter(row[0] for row in data["splits"])
        rows = []
        for code in codes:
            prices = [p for p in data["prices"] if p[0] == code]
            def close(day):
                values = [p[2] for p in prices if p[1].isoformat() == day]
                return str(values[0]) if len(values) == 1 and values[0] > 0 else None
            rows.append(dict(code=code, **coverage[code], first=close(first), last=close(last),
                             dividends=dividends[code], splits=splits[code]))
        return dict(rows=rows, responses=pin[0], sessions=len(data["sessions"]), reused=reused,
                    elapsed_ms=round(1000*(perf_counter()-started)), research_authorized=False)
