"""Read-only inventory of private studio receipts. No scoring or input replay."""

from datetime import datetime, timedelta
from decimal import Decimal
import json
import os
from pathlib import Path
import re
import stat

from quantlab import rotation_batch, rotation_dates, rotation_rules, studio_rules
from quantlab.codec import digest, json_bytes
from quantlab.historian import require

_LIMIT = 64 << 20
_HASH = re.compile("[a-f0-9]{64}")
_PLAN = {"creator", "policy", "frozen_utc"}


def _read(folder, key):
    require(_HASH.fullmatch(key), "Invalid receipt ID")
    fd = os.open(folder / (key + ".json"), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode) and not info.st_mode & 0o077
                and info.st_size <= _LIMIT, "Expected private studio receipt")
        raw = stream.read(_LIMIT + 1)
    require(len(raw) <= _LIMIT and digest(raw) == key, "Receipt checksum mismatch")
    value = json.loads(raw)
    require(isinstance(value, dict) and json_bytes(value) == raw, "Noncanonical receipt")
    return value


def _policy(p):
    schema = p["schema"]
    require(type(schema) is int and schema in (1, 2, 3, 4) and p["research_authorized"] is False
            and p["retrospective"] is True and p["starting_cash_usd"] == "10000", "Unexpected policy")
    single = schema < 3
    spec = (studio_rules if single else rotation_rules).validate(p["spec"])
    dates = ("2017-01-03", "2025-12-31") if single else (
        rotation_dates.entry(spec), rotation_dates.sessions(spec)[-1])
    controls = ["hold", "monthly"] if single else ["equal_hold", "equal_reset"]
    require((p["entry"], p["through"]) == dates and p["controls"] == controls, "Different comparison")
    if schema == 1:
        require(_HASH.fullmatch(p["transfer_sha256"]), "Missing source")
    else:
        require(_HASH.fullmatch(p["bundle_sha256"]) and _HASH.fullmatch(p["qualification_sha256"])
                and p["handoff_sha256"] in (None, p["bundle_sha256"]), "Missing qualification")


def _row(key, saved, family, result):
    p = result["policy"]
    s = p["spec"]
    single = family == "single"
    accounts = result["accounts"]
    require(accounts.keys() == {"strategy", "monthly", "benchmark"}, "Incomplete accounts")
    metrics = {}
    for name, account in accounts.items():
        m = account if single else account["summary"]
        require(_HASH.fullmatch(m["ledger_sha256"]), "Missing account digest")
        for field in ("cagr", "max_drawdown", "turnover"):
            value = m[field]
            require(isinstance(value, str) and len(value) <= 100 and Decimal(value).is_finite()
                    and str(Decimal(value)) == value and abs(Decimal(value).adjusted()) <= 300,
                    "Invalid metric")
        require(Decimal(m["cagr"]) >= -1 and 0 <= Decimal(m["max_drawdown"]) <= 1
                and Decimal(m["turnover"]) >= 0, "Metric outside bounds")
        metrics[name] = m
    m = metrics["strategy"]
    label = ({"volatility": "Volatility target", "trend": "Moving average", "momentum": "Momentum"}[s["signal"]]
             if single else f"Top {s['top_n']} rotation")
    # Compare only accounts built from the same inputs and equity constraints.
    scope = dict(source=p.get("bundle_sha256", p.get("transfer_sha256")),
                 qualification=p.get("qualification_sha256"), equities=s.get("equities"),
                 cap=s["cap_pct"] if single else s["equity_cap_pct"])
    return dict(scope=digest(json_bytes(scope)), cap_pct=scope["cap"], result_id=key, saved_utc=saved, family=family, label=label,
                symbols=[s["symbol"]] if single else s["symbols"], start=p["entry"], through=p["through"],
                defense=s.get("defense", "none"), target_pct=s.get("target_pct"),
                allocation=s.get("allocation", "equal"), frequency=s.get("frequency", "monthly"),
                fee_bp=s["fee_bp"], lookback=s["lookback"], cagr=m["cagr"],
                max_drawdown=m["max_drawdown"], turnover=m["turnover"],
                control_cagr=metrics["monthly"]["cagr"], control_drawdown=metrics["monthly"]["max_drawdown"],
                hold_cagr=metrics["benchmark"]["cagr"], hold_drawdown=metrics["benchmark"]["max_drawdown"])


def _rows(folder, key):
    packet = _read(folder, key)
    if packet.keys() == _PLAN:
        return []
    require(packet.keys() == {"schema", "plan_sha256", "result", "research_authorized"}
            and type(packet["schema"]) is int and packet["schema"] == 1
            and packet["research_authorized"] is False, "Unexpected receipt")
    plan = _read(folder, packet["plan_sha256"])
    result = packet["result"]
    p = plan["policy"]
    require(plan.keys() == _PLAN and plan["creator"]["dirty"] is False
            and json_bytes(result["policy"]) == json_bytes(p), "Plan mismatch")
    stamp = datetime.fromisoformat(plan["frozen_utc"])
    require(stamp.utcoffset() == timedelta(0), "Invalid freeze time")
    saved = stamp.isoformat()
    _policy(p)
    if p["schema"] != 4:
        return [_row(key, saved, "rotation" if p["schema"] == 3 else "single", result)]
    base = dict(p, schema=3)
    grid = base.pop("variants")
    require(json_bytes(grid) == json_bytes(rotation_batch.expand(base["spec"]))
            and len(result["sensitivity"]) == len(grid), "Different grid")
    rows = []
    for case, spec in zip(result["cases"], grid, strict=True):
        require(json_bytes(case["policy"]) == json_bytes(dict(base, spec=spec)), "Different variant")
        rows.append(_row(key, saved, "batch", case))
    return rows


def library(root):
    """Count unreadable documents, ignore plans and publish only complete result groups."""
    folder = Path(root) / "studio-rule"
    report = dict(rows=[], skipped=0, verification="checksum_only", research_authorized=False)
    if folder.is_symlink() or Path(root).is_symlink():
        return dict(report, skipped=1)
    if not folder.exists():
        return report
    if not folder.is_dir() or folder.stat().st_mode & 0o077:
        return dict(report, skipped=1)
    for path in sorted(folder.glob("*.json")):
        try:
            report["rows"].extend(_rows(folder, path.stem))
        except (OSError, ArithmeticError, ValueError, TypeError, AttributeError, KeyError, IndexError, RecursionError):
            report["skipped"] += 1
    report["rows"].sort(key=lambda row: row["saved_utc"], reverse=True)
    return report
