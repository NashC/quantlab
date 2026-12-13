"""Read-only portfolio decision report derived from replayed session ledgers."""

from datetime import date
from decimal import Context, Decimal, localcontext
from html import escape
from pathlib import Path

from quantlab.calendar import xnys
from quantlab.codec import json_bytes
from quantlab.contracts import DataKind
from quantlab.crisis_replay import crisis_replay
from quantlab.diagnostics import drawdown_detail
from quantlab.portfolio import PortfolioResult, Rebalance
from quantlab.robustness import HORIZONS, robustness
from quantlab.study_registration import STRESS_WINDOWS, WEIGHTS

_NAMES = {
    "candidate": "Candidate",
    "passive": "Passive 80/20",
    "defensive": "Defensive 60/40",
    "equity": "SPY",
}
_SPY_WINDOW = "SPY peak to trough"
_ROLLING = 252


def _check_scenarios(scenarios: dict[str, dict[str, PortfolioResult]]) -> None:
    if scenarios.keys() != {"5", "15"} or any(p.keys() != _NAMES.keys() for p in scenarios.values()):
        raise ValueError("Expected all four study portfolios at both entry costs")
    primary = scenarios["5"]
    base = primary["candidate"]
    dates = [row.session for row in base.ledger]
    if len(dates) < 2 or dates[0] >= dates[-1]:
        raise ValueError("A study requires at least one return")
    calendar = xnys(dates[0], dates[-1])
    if dates != [d.date() for d in calendar.sessions_in_range(dates[0], dates[-1])]:
        raise ValueError("Study ledger has incomplete XNYS sessions")
    for fee, portfolios in scenarios.items():
        for arm, result in portfolios.items():
            if (result.snapshot_sha256 != base.snapshot_sha256 or result.data_kind is not base.data_kind
                    or result.fee_basis_points_per_leg != Decimal(fee)
                    or result.starting_cash_usd != base.starting_cash_usd
                    or result.frequency is not Rebalance.BUY_AND_HOLD
                    or dict(result.target_weights) != {k: Decimal(v) for k, v in WEIGHTS[arm].items()}
                    or [row.session for row in result.ledger] != dates):
                raise ValueError("Study inputs differ across portfolios or entry costs")
            if (result.cagr is None or not result.cagr.is_finite() or not result.max_drawdown.is_finite()
                    or result.ending_wealth_usd != result.ledger[-1].wealth_after_fees_usd
                    or result.max_drawdown != max(row.drawdown for row in result.ledger)):
                raise ValueError("Missing or inconsistent study metrics")


def decision(registration: dict, scenarios: dict[str, dict[str, PortfolioResult]]) -> dict:
    """Use only the two primary portfolios and the 5 bp cost case for the decision."""
    _check_scenarios(scenarios)
    minimum = Decimal(registration["min_drawdown_relief"])
    maximum = Decimal(registration["max_growth_cost"])
    if not all(x.is_finite() and 0 <= x <= 1 for x in (minimum, maximum)):
        raise ValueError("Expected fractional decision thresholds")
    passive, candidate = scenarios["5"]["passive"], scenarios["5"]["candidate"]
    # Retain small differences between 50-digit accounting values, even near a threshold.
    with localcontext(Context(prec=110)):
        relief = passive.max_drawdown - candidate.max_drawdown
        cost = passive.cagr - candidate.cagr
    drawdown_passed = relief >= minimum
    growth_passed = cost <= maximum
    return dict(
        status="worth_observation" if drawdown_passed and growth_passed else "keep_passive",
        min_drawdown_relief=minimum, max_growth_cost=maximum,
        drawdown_relief=relief, growth_cost=cost,
        drawdown_passed=drawdown_passed, growth_passed=growth_passed,
    )


def diagnostics(portfolios: dict[str, PortfolioResult]) -> dict:
    """Use each path's own drawdown dates, then compare every path on identical intervals."""
    days = ["initial_cash", *(m.session for m in portfolios["equity"].ledger)]
    paths = {
        arm: [p.starting_cash_usd, *(m.wealth_after_fees_usd for m in p.ledger)]
        for arm, p in portfolios.items()
    }

    def returns(start, end):
        if start not in days or end not in days:
            return None
        first, last = days.index(start), days.index(end)
        return {arm: path[last] / path[first] - 1 for arm, path in paths.items()}

    with localcontext(Context(prec=50)):
        drawdowns = {arm: drawdown_detail(days, path) for arm, path in paths.items()}
        for arm, detail in drawdowns.items():
            if (detail["loss"] if detail else 0) != portfolios[arm].max_drawdown:
                raise ValueError("Study drawdown differs from the ledger")
        spy = drawdowns["equity"]
        stress = {_SPY_WINDOW: returns(spy["peak"], spy["trough"]) if spy else None}
        for label, (first, last) in STRESS_WINDOWS.items():
            stress[label] = returns(date.fromisoformat(first), date.fromisoformat(last))
    details = dict(drawdowns=drawdowns, stress=stress)
    if "defensive" in portfolios and "candidate" in portfolios:
        candidate = portfolios["candidate"]
        bills = portfolios["defensive"]
        with localcontext(Context(prec=110)):
            details["same_equity"] = dict(
                ending_wealth_difference_usd=candidate.ending_wealth_usd - bills.ending_wealth_usd,
                annual_growth_difference=candidate.cagr - bills.cagr,
                drawdown_relief=bills.max_drawdown - candidate.max_drawdown,
            )
    return details


def _table(title, columns, rows):
    headers = "".join(f'<th scope="col">{label}</th>' for label in columns)
    body = []
    for label, *values in rows:
        cells = "".join(f"<td>{value}</td>" for value in values)
        body.append(f'<tr><th scope="row">{label}</th>{cells}</tr>')
    return (f'<div class="scroll" role="region" aria-label="{title}" tabindex="0">'
            f'<table aria-label="{title}"><thead><tr>{headers}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>')


def _performance(portfolios, fee):
    rows = []
    for arm, label in _NAMES.items():
        p = portfolios[arm]
        rows.append((label, f"${p.ending_wealth_usd:,.2f}", f"{p.cagr:.2%}", f"{p.max_drawdown:.2%}",
                     f"{p.turnover:.2%}", f"${p.fees_usd:,.2f}"))
    return _table(f"Full period at {fee} bp",
                  ["Portfolio", "Ending wealth", "CAGR", "Max drawdown", "Turnover", "Fees"], rows)


def _weights(portfolios):
    rows = []
    for arm, label in _NAMES.items():
        p = portfolios[arm]
        entry = dict(p.target_weights)
        final = {s.symbol: s.weight_after_close for s in p.ledger[-1].sleeves}
        rows.append([label, *(f"{entry.get(s, 0):.0%} → {final.get(s, 0):.2%}" for s in ("SPY", "IEF", "BIL"))])
    return _table("Entry and closing weights", ["Portfolio", "SPY", "IEF", "BIL"], rows)


def _same_equity(details):
    delta = details["same_equity"]
    wealth = delta["ending_wealth_difference_usd"]
    return _table(
        "Intermediate Treasuries versus bills",
        ["Comparison", "Ending wealth difference", "CAGR difference", "Drawdown relief"],
        [("Candidate vs defensive", f"{'−' if wealth < 0 else '+'}${abs(wealth):,.2f}",
          f"{delta['annual_growth_difference'] * 100:+.2f} pp", f"{delta['drawdown_relief'] * 100:+.2f} pp")],
    )


def _peak(day):
    return "Pre-entry cash" if day == "initial_cash" else str(day)


def _episodes(drawdowns):
    rows = []
    for arm, label in _NAMES.items():
        info = drawdowns[arm]
        if info is None:
            rows.append((label, "No loss interval", "—", "—", "—"))
        else:
            rows.append((label, _peak(info["peak"]), info["trough"], info["recovery"] or "Open",
                         info["days_from_trough"]))
    return _table("Largest drawdown by portfolio",
                  ["Portfolio", "Peak", "Trough", "Recovery", "Days from trough"], rows)


def _stress(details):
    spy = details["drawdowns"]["equity"]
    dates = "No loss interval" if not spy else f'{_peak(spy["peak"])} → {spy["trough"]}'
    rows = []
    for label, values in details["stress"].items():
        window = dates if label == _SPY_WINDOW else " → ".join(STRESS_WINDOWS[label])
        cells = ["Unavailable"] * len(_NAMES) if values is None else [f"{values[key]:+.2%}" for key in _NAMES]
        rows.append([f"{label}<small>{window}</small>", *cells])
    return _table("Common stress returns", ["Period", *_NAMES.values()], rows)


def _replay(windows):
    sections = []
    for name, event in windows.items():
        if event is None:
            sections.append(f'<p class="sub short">{name} · Unavailable</p>')
            continue
        rows, declines = [], []
        for key, label in _NAMES.items():
            result = event["portfolios"][key]
            draw = result["drawdown"]
            if draw:
                pieces = draw["contributions"]
                declines.append([label, f'{draw["peak"]} → {draw["trough"]}',
                                 *(f'{pieces[s] * 100:+.2f} pp' if s in pieces else "—"
                                   for s in ("SPY", "IEF", "BIL")), f'{-draw["loss"]:.2%}'])
            contributions = result["contributions"]
            rows.append([
                label, f'{result["gain"]:+.2%}',
                *(f'{contributions[s] * 100:+.2f} pp' if s in contributions else "—"
                  for s in ("SPY", "IEF", "BIL")),
                f'{draw["loss"]:.2%}' if draw else "No decline",
                draw["peak"] if draw else "—", draw["trough"] if draw else "—",
                (draw["recovery"] or "Open") if draw else "—",
                draw["sessions_from_trough"] if draw else "—",
            ])
        table = _table(name + " replay", ["Portfolio", "Return", "SPY", "IEF", "BIL", "Max loss",
                                         "Peak", "Trough", "Recovery", "Sessions from low"], rows)
        if declines:
            table += '<p class="sub">Peak to trough · Each row uses its own peak wealth. Positive contributions cushioned the loss. Portfolios with no decline are omitted.</p>'
            table += _table(name + " peak to trough", ["Portfolio", "Peak → trough", "SPY", "IEF", "BIL",
                                                        "Net change"], declines)
        sections.append(f'<details open><summary>{name} · {event["start"]} → {event["end"]} · '
                        f'{event["intervals"]} returns</summary>{table}</details>')
    return f"""<article id="replay"><h2 class="bar">Crisis replay · 5 bp</h2>
        <p class="sub short">Each ETF contributes percentage points of opening wealth over the selected dates.
        Positions carry over from entry. Maximum loss uses only peaks and troughs inside the window.
        Recovery follows that peak through the study cutoff. Open losses show elapsed sessions through cutoff.</p>
        {''.join(sections)}</article>"""


def _robustness(stats):
    def percent(value):
        return "Unavailable" if value is None else f"{value:.1%}"

    data = stats["portfolios"]
    rows = []
    for arm, label in _NAMES.items():
        capture = data[arm]["capture"]
        water = data[arm]["underwater"]
        longest, current = water["longest"], water["current"]
        recovery = water["median_recovery_days"]
        rows.append([
            label, percent(capture["up"]), percent(capture["down"]), percent(water["fraction_below"]),
            f'{longest["elapsed_days"]:,} days' if longest else "—",
            _peak(longest["peak"]) if longest else "—",
            (longest["recovery"] or "Open") if longest else "—",
            f'{current["elapsed_days"]:,} days' if current else "At high",
            f'{recovery:,g} days ({water["recovered"]})' if recovery is not None else "—",
        ])
    capture = _table("Daily capture and recovery",
                     ["Portfolio", "Upside", "Downside", "Below high", "Longest spell",
                      "From peak", "Recovered", "Current spell", "Median (count)"], rows)
    windows = []
    for n in HORIZONS:
        title = f"{n // 252} year{'s' if n > 252 else ''} · {n:,} intervals"
        sample = data["candidate"]["rolling"][str(n)]
        if sample is None:
            windows.append(f'<p class="sub short">{title} · Unavailable until {n+1:,} closes</p>')
            continue
        rows, spreads = [], []
        for arm, label in _NAMES.items():
            r = data[arm]["rolling"][str(n)]
            rows.append([label, percent(r["win_rate"]) if arm != "passive" else "Baseline",
                         f'{r["median_return"]:+.2%}', f'{r["worst_return"]:+.2%}',
                         f'{r["worst_start"]} → {r["worst_end"]}', f'{r["benchmark_same_window"]:+.2%}'])
            if arm != "passive":
                spreads.append([label, f'{r["wins"]:,} / {r["ties"]:,} / {r["losses"]:,}',
                                f'{r["median_excess_return"] * 100:+.2f} pp',
                                f'{r["worst_excess_return"] * 100:+.2f} pp',
                                f'{r["worst_excess_start"]} → {r["worst_excess_end"]}',
                                f'{r["portfolio_at_worst_excess"]:+.2%}', f'{r["benchmark_at_worst_excess"]:+.2%}'])
        table = _table(title, ["Portfolio", "Beat 80/20", "Median", "Worst", "Worst window", "80/20 then"], rows)
        table += _table(title + " versus 80/20",
                        ["Versus 80/20", "Wins / ties / losses", "Median gap", "Worst gap",
                         "Worst gap window", "Portfolio then", "80/20 then"], spreads)
        windows.append(f'<details{" open" if n == 252 else ""}><summary>{title} · '
                       f'{sample["windows"]:,} windows</summary>{table}</details>')
    return f"""<article id="rolling-summary"><h2 class="bar">Rolling comparisons</h2>
      <p class="sub short">Overlapping close-to-close total returns at 5 bp. Each gap subtracts 80/20 over the same dates, in percentage points (pp). The worst gap and worst return can occur in different windows. These comparisons leave the decision unchanged.</p>
      {''.join(windows)}
    </article>
    <article><h2 class="bar">Capture and time underwater</h2>
      {capture}
      <p class="sub">Mean daily return relative to 80/20 on its {stats['up_intervals']:,} up and {stats['down_intervals']:,} down days. Flat days excluded. Negative downside capture means a gain on average on down days.</p>
      <p class="sub short">Below high counts the share of closes below the previous peak, starting with cash. Spells run in calendar days from peak to recovery or cutoff. The median and count cover recovered spells only. Open spells may last longer.</p>
    </article>"""


def _chart_data(portfolios):
    paths = []
    with localcontext(Context(prec=50)):
        for arm, name in _NAMES.items():
            ledger = portfolios[arm].ledger
            wealth = [row.wealth_after_fees_usd for row in ledger]
            rolling = [float(end / start - 1) for start, end in zip(wealth, wealth[_ROLLING:])]
            paths.append(dict(name=name, wealth=list(map(float, wealth)), rolling=rolling,
                              drawdown=[-float(row.drawdown) for row in ledger]))
    return dict(dates=[row.session for row in portfolios["equity"].ledger], paths=paths, window=_ROLLING)


def _criterion(label, value, direction, threshold, passed):
    tone, state = ("good", "Met") if passed else ("caution", "Missed")
    return f"""<div class="measure">
      <div>{label} <b class="{tone}">{state}</b></div>
      <strong>{value * 100:+.2f} pp</strong>
      <p class="sub">{direction} {threshold * 100:.2f} pp</p>
    </div>"""


def render_dashboard(registration: dict, release: dict, scenarios: dict[str, dict[str, PortfolioResult]]) -> str:
    """Return a standalone private report. The caller verifies registration and release replay."""
    # Formatting contributes to the replay hash, including rounding of percentages.
    with localcontext(Context(prec=50)):
        return _render(registration, release, scenarios)


def _render(registration, release, scenarios):
    result = decision(registration, scenarios)
    primary = scenarios["5"]
    details = diagnostics(primary)
    base = primary["candidate"]
    synthetic = base.data_kind is DataKind.SYNTHETIC
    if not synthetic and (
            registration["release_sha256"] != release["release_sha256"]
            or release["snapshot_sha256"] != base.snapshot_sha256
            or registration["first_session"] != base.ledger[0].session.isoformat()
            or registration["last_session"] != base.ledger[-1].session.isoformat()
            or Decimal(registration["starting_cash_usd"]) != base.starting_cash_usd):
        raise ValueError("Dashboard inputs differ from the registered dataset or mandate")
    stage = "Synthetic example" if synthetic else "Retrospective study"
    outcome = ("Worth prospective observation" if result["status"] == "worth_observation"
               else "Keep the passive baseline")
    threshold_one = _criterion("Drawdown relief", result["drawdown_relief"], "At least",
                               result["min_drawdown_relief"], result["drawdown_passed"])
    threshold_two = _criterion("Growth cost", result["growth_cost"], "At most",
                               result["max_growth_cost"], result["growth_passed"])
    first, last = base.ledger[0].session, base.ledger[-1].session
    chart = json_bytes(_chart_data(primary)).decode().replace("<", r"\u003c")
    assets = Path(__file__).parent / "dashboard"
    style = (assets / "style.css").read_text(encoding="utf-8") + (assets / "study.css").read_text(encoding="utf-8")
    script = (assets / "study.js").read_text(encoding="utf-8")
    return f"""<!doctype html>
<html lang="en" class="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>QuantLab · Portfolio study · {stage}</title>
<style>{style}</style>
</head>
<body id="top">
<header><div class="wrap top"><a href="#top" class="brand">QuantLab</a>
  <div class="tools"><span class="local"><i></i>Offline</span>
    <button id="theme" aria-label="Switch color theme">Light</button></div>
</div></header>
<main class="wrap">
  <div class="heading"><div>
    <div class="title"><h1>Portfolio study</h1><span class="badge">{stage}</span></div>
    <p class="sub">{first} → {last} · {len(base.ledger):,} closes · ${base.starting_cash_usd:,.2f} at entry · Buy and hold</p>
  </div></div>
  <section aria-label="Study results">
    <article class="screen">
      <div class="outcome">
        <p class="sub">{"Invented prices · Example outcome" if synthetic else "Historical comparison · No protected holdout"}</p>
        <h2>{outcome}</h2>
        <p>Candidate · 60% SPY, 20% IEF, 20% BIL</p>
        <p>Baseline · 80% SPY, 20% BIL · Both pay 5 bp at entry.</p>
      </div>
      {threshold_one}{threshold_two}
    </article>
    <article class="chart" hidden>
      <div class="charthead"><h2>Performance</h2><div class="switch" role="group" aria-label="Measure">
        <button data-measure="wealth">Wealth</button>
        <button data-measure="drawdown">Drawdown</button>
        <button data-measure="rolling">Rolling return</button>
      </div></div>
      <div id="readout"></div>
      <div class="frame">
        <canvas id="series" role="img" aria-label="Portfolio paths by close. Use the session slider for values."></canvas>
        <div id="cursor"></div>
      </div>
      <div class="axis"><span>{first}</span><time id="mark"></time><span>{last}</span></div>
      <input type="range" aria-label="Inspect session" id="session" min="0" max="{len(base.ledger)-1}">
      <p class="sub" id="description"></p>
    </article>
    <article>
      <h2 class="bar">Full period · 5 bp</h2>
      {_performance(primary, 5)}
      <p class="sub">Compound annual growth includes entry fees. Maximum drawdown measures loss from each portfolio’s own high, including starting cash.</p>
      <details id="sensitivity"><summary>Cost sensitivity · 15 bp</summary>
        {_performance(scenarios["15"], 15)}
        <p class="sub">Higher costs reduce cash available at entry. The portfolios stay invested through the last close.</p>
      </details>
    </article>
    <article><h2 class="bar">Intermediate Treasuries versus bills</h2>
      {_same_equity(details)}
      <p class="sub">Both portfolios start at 60% SPY. The candidate replaces 20% of the portfolio in BIL with IEF. Positive values favor the candidate. Only the 80/20 comparison determines the decision.</p>
    </article>
    <article><h2 class="bar">Allocation drift</h2>
      {_weights(primary)}
      <p class="sub">Entry → final close. Each holding’s weight changes with its returns.</p>
    </article>
    {_robustness(robustness(primary))}
    <article><h2 class="bar">Largest drawdown and recovery</h2>
      {_episodes(details["drawdowns"])}
      <p class="sub">Calendar days run from the trough until the first close back at the peak, or until the cutoff for open losses.</p>
    </article>
    <article><h2 class="bar">Shared stress windows</h2>
      {_stress(details)}
      <p class="sub">Net wealth change over identical dates for every portfolio. A partial window is unavailable.</p>
    </article>
    {_replay(crisis_replay(primary))}
    <article><details id="evidence"><summary>Decision inputs and sources</summary>
      <p class="sub">Subtract the candidate from the passive portfolio for each measure. A negative growth cost means the candidate grew faster. The tests use full-precision fractions before display in percentage points (pp).</p>
      <dl>
        <dt>Drawdown relief</dt><dd><code>{result["drawdown_relief"]}</code> · minimum {result["min_drawdown_relief"]}</dd>
        <dt>Growth cost</dt><dd><code>{result["growth_cost"]}</code> · maximum {result["max_growth_cost"]}</dd>
        <dt>{"Demo settings" if synthetic else "Registration"} SHA-256</dt><dd><code>{escape(registration["registration_sha256"])}</code></dd>
        {"" if synthetic else f'<dt>Release SHA-256</dt><dd><code>{escape(release["release_sha256"])}</code></dd>'}
        <dt>Snapshot SHA-256</dt><dd><code>{escape(base.snapshot_sha256)}</code></dd>
      </dl>
    </details></article>
  </section>
</main>
<footer class="wrap"><span>QuantLab · {stage}</span><a href="#top">Back to top ↑</a></footer>
<script type="application/json" id="paths">{chart}</script>
<script>{script}</script>
</body></html>"""
