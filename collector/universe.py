"""Daily EODHD secondary feed coverage. The weekly pair keeps priority."""
import collect


SYMBOLS = collect.SYMBOLS + ("QQQ", "IWM", "EFA", "EEM", "TLT", "IEF", "GLD", "VNQ")
PLAN = tuple(
    (symbol, kind)
    for symbol in SYMBOLS
    for kind in (collect.ENDPOINTS if symbol in collect.SYMBOLS else ("eod",))
)


def check_distinct(seen, symbol, bars):
    """Detect a repeated raw series even when JSON order or adjustment factors differ."""
    series = tuple(bars[day][:5] for day in sorted(bars))
    if series in seen:
        raise collect.Reject(f"Duplicate price and volume history for {seen[series]} and {symbol}")
    seen[series] = symbol


def describe():
    """Offline plan for a fresh UTC budget. Actual spending requires ledger preflight."""
    return {
        "source": "EODHD",
        "purpose": "secondary_review",
        "coverage": {
            f"{symbol}.US": [kind for ticker, kind in PLAN if ticker == symbol]
            for symbol in SYMBOLS
        },
        "planned_calls": len(PLAN),
        "local_daily_limit": collect.DAILY_LIMIT,
        "headroom_before_other_usage": collect.DAILY_LIMIT - len(PLAN),
        "minimum_spacing_seconds": collect.SPACING.total_seconds(),
    }
