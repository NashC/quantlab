"""Run the registered Treasury substitution study on an approved paired price release."""

import json
import tomllib
from datetime import date, datetime
from decimal import Context, Decimal, localcontext
from pathlib import Path

from quantlab.calendar import xnys
from quantlab.codec import digest, json_bytes
from quantlab.contracts import (
    SCHEMA_VERSION, DataKind, SessionBar, SnapshotManifest, SourceRow, ValidatedDataset,
)
from quantlab.crisis_replay import crisis_replay
from quantlab.dashboard.builder import synthetic_dataset
from quantlab.history import _blob, _directory, _publish
from quantlab.history_coverage import STARTS
from quantlab.history_sources import _members
from quantlab.ingest import _export_names, _export_rows
from quantlab.lineage import _provenance
from quantlab.portfolio import Rebalance, _account, _aligned_bars, ordered_weights
from quantlab.robustness import robustness
from quantlab.study_registration import WEIGHTS, protocol, register, template, verified_inputs


def _source_rows(objects, source, name, symbols, start, end):
    """Locate the actual CSV member and one-based data row, including pre-window rows."""
    data = _blob(objects, source["files"][name])
    found = {}
    for member, raw in _members(name, data):
        sha = digest(raw)
        _, rows = _export_rows(member, raw, per_symbol=name.lower().endswith(".zip"), symbols=STARTS)
        for number, day, symbol, values in rows:
            if symbol in symbols and start <= day <= end:
                found[symbol, day] = SourceRow(sha, number), values["close"]
    return found


def _market_dataset(home, registration, release):
    root = _directory(home / "history")
    objects = root / "objects"
    snapshot = json.loads(_blob(root / "snapshots", release["snapshot_sha256"]))
    if snapshot["provider"] != "Marilux" or snapshot["normalized_sha256"] != release["normalized_sha256"]:
        raise ValueError("Expected the released paired Marilux price history")
    panels = json.loads(_blob(objects, release["normalized_sha256"]))
    first = date.fromisoformat(registration["first_session"])
    last = date.fromisoformat(registration["last_session"])
    calendar = xnys(first, last)
    observed = datetime.fromisoformat(snapshot["observed_at_utc"])
    bars = []
    for source in snapshot["sources"]:
        selected = sorted(set(registration["symbols"]).intersection(source["symbols"]))
        if not selected:
            continue
        retrieved = datetime.fromisoformat(source["retrieval_upper_bound_utc"])
        settings = tomllib.loads(_blob(objects, source["files"]["bundle.toml"]).decode())
        raw, adjusted = (
            _source_rows(objects, source, name, selected, first, last) for name in _export_names(settings)
        )
        for symbol in selected:
            for row in panels[symbol]["bars"]:
                day = date.fromisoformat(row["date"])
                if not first <= day <= last:
                    continue
                raw_ref, close = raw[symbol, day]
                adjusted_ref, adjusted_close = adjusted[symbol, day]
                if close != row["close"] or adjusted_close != row["adjusted_close"]:
                    raise ValueError("Released closing prices differ from source rows")
                bars.append(SessionBar(
                    symbol, day, calendar.session_close(day).to_pydatetime(),
                    Decimal(row["open"]), Decimal(row["high"]), Decimal(row["low"]),
                    Decimal(close), Decimal(row["volume"]), Decimal(adjusted_close),
                    raw_ref, adjusted_ref, retrieved, observed,
                ))
    bars.sort(key=lambda b: (b.session, b.symbol))
    sources = sorted({ref.sha256 for bar in bars for ref in (bar.raw_source, bar.adjusted_source)})
    manifest = SnapshotManifest(
        release["snapshot_sha256"], SCHEMA_VERSION, DataKind.MARKET, snapshot["provider"],
        snapshot["calendar"], snapshot["calendar_version"], tuple(sources), digest(json_bytes(bars)),
    )
    return ValidatedDataset(manifest, tuple(bars))


def _check_accounting(result, panel, weights, cash, fee):
    """Independently mark fixed units and reconcile each close and the final statistics."""
    def check(actual, expected):
        if not actual.is_finite() or abs(actual - expected) > Decimal("1e-43") * max(1, abs(expected)):
            raise ValueError("Independent portfolio calculation disagrees with the ledger")

    with localcontext(Context(prec=65)):
        invested = cash * 10000 / (10000 + fee)
        units = {bar.symbol: invested * weights[bar.symbol] / bar.adjusted_close for bar in panel[0]}
        peak = previous = cash
        deepest = Decimal(0)
        for i, (row, mark) in enumerate(zip(panel, result.ledger, strict=True)):
            if (mark.session != row[0].session or mark.close_utc != row[0].close_utc
                    or mark.action != ("entry" if i == 0 else "hold")):
                raise ValueError("Unexpected portfolio session or execution")
            wealth = sum(units[bar.symbol] * bar.adjusted_close for bar in row)
            peak = max(peak, wealth)
            loss = (peak - wealth) / peak
            deepest = max(deepest, loss)
            check(mark.wealth_before_fees_usd, wealth if i else cash)
            check(mark.wealth_after_fees_usd, wealth)
            check(mark.gross_interval_return, (wealth - previous) / previous if i else 0)
            check(mark.net_interval_return, (wealth - previous) / previous)
            check(mark.drawdown, loss)
            check(mark.fees_usd, 0 if i else cash - invested)
            check(mark.traded_usd, 0 if i else invested)
            check(mark.turnover, 0 if i else invested / cash)
            for column, (bar, sleeve) in enumerate(zip(row, mark.sleeves, strict=True)):
                if (sleeve.symbol != bar.symbol or sleeve.adjusted_source != bar.adjusted_source
                        or sleeve.raw_source != bar.raw_source or sleeve.raw_close != bar.raw_close
                        or sleeve.adjusted_close != bar.adjusted_close):
                    raise ValueError("Unexpected portfolio price or source")
                value = units[bar.symbol] * bar.adjusted_close
                check(sleeve.marked_usd, value if i else 0)
                prior = units[bar.symbol] * panel[i - 1][column].adjusted_close if i else 0
                check(sleeve.weight_for_interval, prior / previous)
                check(sleeve.after_usd, value)
                check(sleeve.trade_usd, 0 if i else value)
                check(sleeve.weight_after_close, value / wealth)
            previous = wealth
        days = (panel[-1][0].session - panel[0][0].session).days
        check(result.ending_wealth_usd, previous)
        check(result.cagr, ((previous / cash).ln() * Decimal("365.25") / days).exp() - 1)
        check(result.max_drawdown, deepest)
        check(result.fees_usd, cash - invested)
        check(result.turnover, invested / cash)


def _scenarios(dataset, rules):
    symbols = rules["symbols"]
    first = date.fromisoformat(rules["first_session"])
    last = date.fromisoformat(rules["last_session"])
    panel = _aligned_bars(dataset, symbols, first, last)
    cash = Decimal(rules["starting_cash_usd"])
    frequency = Rebalance(rules["rebalance"])
    scenarios = {rules["primary_fee_bp"]: {}, rules["sensitivity_fee_bp"]: {}}
    for name, allocation in rules["weights"].items():
        weights = {symbol: Decimal(value) for symbol, value in allocation.items()}
        tickers, target = ordered_weights(weights)
        positions = [symbols.index(symbol) for symbol in tickers]
        selected = tuple(tuple(row[i] for i in positions) for row in panel)
        for fee, comparisons in scenarios.items():
            result = _account(dataset.manifest, selected, tickers, target, frequency, cash, Decimal(fee))
            _check_accounting(result, selected, weights, cash, Decimal(fee))
            comparisons[name] = result
    return scenarios


def demo() -> str:
    from quantlab.study_dashboard import render_dashboard

    dataset = synthetic_dataset()
    rules = dict(protocol(), first_session=dataset.bars[0].session.isoformat(),
                 last_session=dataset.bars[-1].session.isoformat())
    return render_dashboard(dict(rules, registration_sha256=digest(json_bytes(rules))),
                            {}, _scenarios(dataset, rules))


def _comparison(dataset, registered, release):
    """Package the same eight ledgers and dashboard for the synthetic rehearsal and registered run."""
    from quantlab.study_dashboard import decision, diagnostics, render_dashboard

    scenarios = _scenarios(dataset, registered)
    files = {"dashboard": render_dashboard(registered, release, scenarios).encode()}
    results = {}
    for fee, portfolios in scenarios.items():
        summaries = {}
        for name, result in portfolios.items():
            ledger = json_bytes(result.ledger)
            files[f"{fee}/{name}"] = ledger
            summaries[name] = dict(
                ledger_sha256=digest(ledger), sessions=len(result.ledger), cagr=result.cagr,
                ending_wealth_usd=result.ending_wealth_usd, max_drawdown=result.max_drawdown,
                turnover=result.turnover, fees_usd=result.fees_usd,
                closing_weights={s.symbol: s.weight_after_close for s in result.ledger[-1].sleeves},
            )
        results[fee] = dict(portfolios=summaries, diagnostics=diagnostics(portfolios),
                            robustness=robustness(portfolios), crisis_replay=crisis_replay(portfolios))
    return files, results, decision(registered, scenarios)


def _build(home, registration_id, evidence, *, archived=None):
    revision = _provenance()
    if archived is not None and archived["provenance"] != revision:
        raise ValueError("Use the original study revision and environment for replay")
    registered, release = verified_inputs(home, registration_id, evidence)
    if archived is not None and (registered["protocol_sha256"] != archived["protocol_sha256"]
                                 or json_bytes(release) != json_bytes(archived["release"])):
        raise ValueError("Study protocol or release differs from the archived receipt")
    dataset = _market_dataset(home, registered, release)
    files, results, outcome = _comparison(dataset, registered, release)
    if _provenance() != revision:
        raise ValueError("Study environment changed during calculation")
    receipt = dict(
        schema_version=1, purpose="registered_market_study", registration_sha256=registration_id,
        protocol_sha256=registered["protocol_sha256"], release=release, provenance=revision,
        dataset=dataset.manifest, results=results, decision=outcome,
        dashboard_sha256=digest(files["dashboard"]),
    )
    return receipt, files


def run_study(home: Path, registration_id: str, evidence: Path, *, verify_before_publish=None) -> str:
    receipt, files = _build(home, registration_id, evidence)
    if verify_before_publish is not None:
        verify_before_publish(receipt, files)
    key = digest(json_bytes(receipt))
    try:
        _publish(home, "market-studies", receipt, [files])
    except FileExistsError:
        _compare(home, key, receipt, files)
    return key


def _compare(home, key, receipt, files):
    root = _directory(home / "history")
    if _blob(root / "market-studies", key) != json_bytes(receipt):
        raise ValueError("Market study replay differs from the archived receipt")
    for data in files.values():
        if _blob(root / "objects", digest(data)) != data:
            raise ValueError("Market study artifact differs from replay")


def saved_receipt(home: Path, key: str):
    saved = json.loads(_blob(_directory(home / "history") / "market-studies", key))
    if not isinstance(saved, dict) or saved.get("purpose") != "registered_market_study":
        raise ValueError("Expected a market study receipt")
    return saved


def replay(home: Path, key: str, evidence: Path):
    saved = saved_receipt(home, key)
    receipt, files = _build(home, saved["registration_sha256"], evidence, archived=saved)
    _compare(home, key, receipt, files)
    return receipt, files


def arguments(commands):
    parser = commands.add_parser("market-study", help="Register, run and replay the Treasury comparison")
    operations = parser.add_subparsers(dest="operation", required=True)
    operations.add_parser("template", help="Print the proposed owner registration as JSON")
    operations.add_parser("demo", help="Print an offline dashboard using invented prices")
    from quantlab.study_workflow import arguments as workflow_arguments
    workflow_arguments(operations)
    for operation in ("register", "verify-registration", "run", "replay"):
        command = operations.add_parser(operation)
        command.add_argument("--events", type=Path, required=True, help="Independent issuer evidence directory")
        if operation == "register":
            command.add_argument("owner_file", type=Path)
        elif operation == "replay":
            command.add_argument("study_sha256")
            output = command.add_mutually_exclusive_group()
            output.add_argument("--dashboard", action="store_true", help="Print verified HTML")
            output.add_argument("--ledger", choices=sorted(WEIGHTS), help="Print one verified ledger")
            command.add_argument("--fee", choices=("5", "15"), help="Ledger fee in bp, default 5")
        else:
            command.add_argument("registration_sha256")


def run(args, home):
    if args.operation in ("check", "execute", "confirm"):
        from quantlab.study_workflow import run as workflow_run
        return workflow_run(args, home)
    if args.operation == "template":
        print(json.dumps(template(), indent=2))
        return
    if args.operation == "demo":
        print(demo(), end="")
        return
    if args.operation == "register":
        output = register(home, args.owner_file, args.events)
    elif args.operation == "verify-registration":
        output, _ = verified_inputs(home, args.registration_sha256, args.events)
    elif args.operation == "run":
        output = dict(study_sha256=run_study(home, args.registration_sha256, args.events))
    else:
        if args.fee and not args.ledger:
            raise ValueError("Use --fee with --ledger")
        output, files = replay(home, args.study_sha256, args.events)
        if args.dashboard or args.ledger:
            name = "dashboard" if args.dashboard else f"{args.fee or '5'}/{args.ledger}"
            print(files[name].decode(), end="")
            return
    print(json_bytes(output).decode(), end="")
