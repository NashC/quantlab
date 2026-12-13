"""Build a private historical ETF explorer from verified local data."""
import argparse
import base64
import hashlib
import json
import os
import sys
import tempfile
from datetime import date
from decimal import Decimal
from pathlib import Path

import duckdb

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE))
from archive_screen import screen
from historian import HOME, read, require


def display(value):
    if isinstance(value, Decimal):
        text = format(value, "f")
        return text.rstrip("0").rstrip(".") if "." in text else text
    if isinstance(value, date):
        return value.isoformat()
    raise TypeError(type(value).__name__)


def collect(db, history):
    report = screen(db, history)
    funds = []
    for ticker, item in sorted(report["funds"].items()):
        key = item["snapshot"]
        require(item["research_authorized"] is False, "Unexpected approval")
        manifest = read(history / "snapshots", key)
        source, = manifest["sources"]
        symbol = ticker.removesuffix(".US")
        fund = manifest["funds"][symbol]
        files = source["files"]
        receipt = read(history / "objects", files["receipt.json"])

        def series(table, columns):
            return db.execute(f"SELECT {columns} FROM {table} WHERE snapshot=? AND ticker=? ORDER BY 1",
                              [key, ticker]).fetchall()

        prices = series("prices", "session,close_price,adjusted_close,volume")
        require(prices, "Missing observations")
        require(len(set(item["missing_dates"])) == fund["coverage"]["missing_sessions"],
                f"Cannot locate every missing session for {ticker}. Inspect the archive screen")
        cash = series("distributions", "ex_date,original_amount,adjusted_amount,currency,payable,recorded,declared")
        splits = series("splits", "ex_date,terms")
        flags = [[flag["date"], flag["reason"].replace("_", " "), flag.get("gap_bp"),
                  fund.get("cash_diagnostics", {}).get(flag["date"], "").replace("_", " ")]
                 for flag in fund["validation"]["flags"]]
        endpoints = []
        for kind in ("eod", "div", "splits"):
            name = f"{symbol}-{kind}.json"
            meta = receipt["files"][name]
            endpoints.append([kind, meta["first"], meta["through"], meta["rows"],
                              meta["received"], files[name]])
        funds.append({
            "ticker": ticker, "prices": prices, "cash": cash, "splits": splits, "flags": flags,
            "missing": item["missing_dates"], "excluded": fund["evidence"].get("excluded_zero_volume", []),
            "first": fund["coverage"]["expected_first"], "last": fund["coverage"]["expected_last"],
            "snapshot": key, "receipt": files["receipt.json"], "captured": receipt["completed"],
            "volume": source["volume_basis"], "endpoints": endpoints, "intake": fund["status"],
            "status": item["status"], "blockers": item["blockers"], "warnings": item["warnings"],
            "comparisons": item["comparisons"],
        })
    require(funds, "No ETF captures to explore")
    return funds


def render(funds):
    script = (HERE / "explorer.js").read_text(encoding="utf-8")
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    data = json.dumps(funds, default=display, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    html = (HERE / "explorer.html").read_text(encoding="utf-8")
    css = (HERE / "explorer.css").read_text(encoding="utf-8")
    return html.replace("@DIGEST@", digest).replace("@CSS@", css).replace("@SCRIPT@", script).replace("@FUNDS@", data)


def publish(database, output, history=HOME / "history"):
    folder = output.parent.resolve(strict=True)
    require(output.suffix == ".html" and not any(folder.is_relative_to(root) for root in
            (HERE.parent, history.resolve(), Path.home() / "Library/CloudStorage",
             Path.home() / "Library/Mobile Documents")), "Choose a private local .html destination")
    require(not output.exists() and not output.is_symlink(), "Choose a fresh output")
    with duckdb.connect(str(database), read_only=True, config={"enable_external_access": False}) as db:
        funds = collect(db, history)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        path = Path(tmp) / "page"
        path.write_text(render(funds), encoding="utf-8")
        path.chmod(0o600)
        os.link(path, folder / output.name)
    return {"funds": len(funds), "research_authorized": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(publish(args.database, args.out)))
