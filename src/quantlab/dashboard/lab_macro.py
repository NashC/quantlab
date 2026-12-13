"""Three reconstructed vintages from invented real-time periods, entirely in memory."""

from datetime import UTC, date, datetime, timedelta

from quantlab import macro


def _samples():
    # Include a base year so all twelve displayed inflation rates are defined.
    levels = ("96", "96.6", "97", "97.2", "97.5", "97.7", "98.1", "98.9", "99.2", "99.6", "99.7", "100",
              "100.4", "100.6", "100.7", "100.6", "101", "101.3", "101.2", "101.7", "102", "102.4", "102.6", "103")
    jobs = ("3.7", "3.8", "3.6", "3.5", "3.8", "3.9", "3.8", "3.9", "4.1", "4.0", "3.9", "4.1")
    cpi, unrate = [], []
    for i, value in enumerate(levels, start=1):
        period = date(2022 + i // 12, 1 + i % 12, 1)
        following = (period + timedelta(days=32)).replace(day=1)
        end = "2024-02-13" if period == date(2023, 1, 1) else "."
        cpi.append((str(period), value, str(following.replace(day=12)), end))
        if i > 12:
            end = "2024-02-14" if period == date(2023, 12, 1) else "."
            unrate.append((str(period), jobs[i - 13], str(following.replace(day=5)), end))
    cpi.append(("2023-01-01", "101", "2024-02-14", "."))
    unrate.append(("2023-12-01", "4.2", "2024-02-15", "."))

    # A missing rate on Feb 7 stays missing. A second gap on Feb 13 is later filled.
    aa, a2 = [], []
    for label, release, value in [
        (1, 2, "5.19"), (2, 5, "5.22"), (5, 6, "5.21"), (6, 7, "5.25"), (7, 8, "."),
        (8, 9, "5.28"), (9, 12, "5.31"), (12, 13, "5.28"), (13, 14, "."),
    ]:
        day, start = str(date(2024, 2, label)), str(date(2024, 2, release))
        aa.append((day, "5.02", start, "."))
        a2.append((day, value, start, "2024-02-14" if label == 13 else "."))
    a2.append(("2024-02-13", "5.26", "2024-02-15", "."))
    return {"CPIAUCSL": cpi, "UNRATE": unrate, macro.A2: a2, macro.AA: aa}


def build():
    """Compute visible observations first, then changes against the previous decision."""
    captures = []
    for series, rows in _samples().items():
        header = ("observation_date", series, "realtime_start_date", "realtime_end_date")
        data = "".join("\t".join(row) + "\n" for row in [header, *rows]).encode()
        captures.append(macro._build(series, data, date(2024, 2, 15), datetime(2024, 2, 16, 20, tzinfo=UTC)))

    panels = []
    for day in (14, 15, 16):
        at = datetime(2024, 2, day, 18, tzinfo=UTC)
        panel = macro._panel(captures, at, local_only=False, history=True)
        if panels:
            panel["changes"] = macro._changes(panels[-1], panel)
        panel["input_vintages"] = _input_vintages(panel)
        panels.append(panel)
    return dict(synthetic=True, decisions=panels)


def _input_vintages(panel):
    """Latest visible input period start, including explicit missing observations."""
    obs = panel["observations"]
    cpi = obs["CPIAUCSL"]
    inflation = {}
    for period, current in cpi.items():
        prior = cpi.get(str(int(period[:4]) - 1) + period[4:])
        if prior is not None:
            inflation[period] = max(current["start"], prior["start"])
    return dict(
        cpi_yoy_percent=inflation,
        unemployment_percent={day: row["start"] for day, row in obs["UNRATE"].items()},
        nonfinancial_cp_90d_a2p2_minus_aa_bp={
            day: max(obs[macro.A2][day]["start"], obs[macro.AA][day]["start"])
            for day in obs[macro.A2].keys() & obs[macro.AA].keys()
        },
    )
