"""Ordered, replayable prospective observations. Only observe() reads the live clock."""

import fcntl
import json
from datetime import date, datetime, timedelta
from decimal import Decimal as D, localcontext

from quantlab import records, vintages
from quantlab.codec import digest, json_bytes
from quantlab.contracts import DecisionSession, Portfolio, Stage
from quantlab.ingest import import_window, read_bundle
from quantlab.lineage import _completed_receipt, _provenance, _verified_files, verified_finish
from quantlab.records import attempt, complete, publish, read_json, record, run_path
from quantlab.release import MARKET, FROZEN, authority, frozen, verified_claim
from quantlab.signal import trend_decisions
from quantlab.spec import evaluation_settings

PAPER = Stage.PROSPECTIVE_PAPER
TREND, SPY, MIX = Portfolio


def authorization(home, plan, release_id, *, live_claim=None):
    run = run_path(home, release_id)
    receipt = _completed_receipt(run)
    if (receipt["operation"] != "evaluate" or receipt["freeze"] != plan["freeze"]
            or receipt["stage"] != FROZEN or receipt["data_kind"] != MARKET):
        raise ValueError("Require a matching historical release")
    files = _verified_files(run, receipt)
    claim = verified_claim(plan, run, receipt, files)
    if live_claim is not None and live_claim != claim:
        raise ValueError("Authoritative claim differs from the verified release")
    decision = verified_finish(home, receipt)
    verdict = receipt["disposition"]
    if verdict not in ("extend_paper", "archive", "inconclusive"):
        raise ValueError("Require a valid, replayed release")
    return dict(release=release_id, verdict=verdict, decision_hash=digest(json_bytes(decision)),
                authorized=decision["recorded_at_utc"], plan_hash=digest(json_bytes(plan)),
                stage=PAPER, data_kind=MARKET, freeze=plan["freeze"])


def initial():
    return dict(next_week=1, pending=None, last=None, balances={}, holding="cash", closed=False)


def reconcile(state, dataset, settings):
    """Price each earned interval from one batch. Never infer targets from later closes."""
    pending, last = state["pending"], state["last"]
    if not pending and not last:
        return []
    bars = {(b.session, b.symbol): b for b in dataset.bars}
    days = [b.session for b in dataset.bars if b.symbol == "SPY"]
    if last and (last not in days or last > days[-1]):
        raise ValueError("Missing prior mark in this vintage")
    if pending and pending["fill"] < days[0]:
        raise ValueError("Pending fill is outside this vintage")
    cash = settings.starting_cash_usd
    fee = settings.fee_basis_points_per_leg / 10000
    marks = []
    for day in days:
        if (last and day <= last) or (not last and day < pending["fill"]):
            continue
        fill = pending if pending and day == pending["fill"] else None
        current = [bars[day, symbol] for symbol in ("SPY", "BIL")]
        factors = [b.adjusted_close / bars[last, b.symbol].adjusted_close if last else D(1) for b in current]
        for p in Portfolio:
            entry = p not in state["balances"]
            before = state["balances"].get(p, (D(0), D(0)))
            previous = cash if entry else sum(before)
            sleeves = [v * f for v, f in zip(before, factors, strict=True)]
            pretrade = cash if entry else sum(sleeves)
            traded = D(0)
            if entry or (p == TREND and fill and fill["target"] != state["holding"]):
                sale = D(0) if entry else pretrade
                buy = (pretrade - sale * fee) / (1 + fee)
                traded = sale + buy
                weight = {SPY: D(1), MIX: settings.passive_spy_weight}.get(p)
                if p == TREND:
                    weight = D(int(fill["target"] == "SPY"))
                sleeves = [weight * buy, (1 - weight) * buy]
            state["balances"][p] = sleeves
            marks.append(dict(session=day, portfolio=p, close_utc=current[0].close_utc,
                              gross_return=pretrade / previous - 1, wealth=sum(sleeves),
                              earned_spy_weight=before[0] / previous, spy_weight=sleeves[0] / sum(sleeves),
                              traded_usd=traded, fees=traded * fee,
                              commitment=fill["run"] if fill else None, raw_closes=[b.raw_close for b in current],
                              sources=[b.adjusted_source for b in current] + (
                                  [bars[last, b.symbol].adjusted_source for b in current] if last else []),
                              fill_sources=[b.raw_source for b in current] if traded else []))
        if fill:
            state.update(holding=fill["target"], pending=None)
            pending = None
        state["last"] = last = day
    return marks


def read_batch(home, plan, request, previous, settings):
    if not request["objects"]:
        return None, None
    files = vintages.load(home, request["objects"])
    received = datetime.fromisoformat(request["received"])
    published = vintages.check_times(files, received, plan["sealed"])
    end = date.fromisoformat(request["through"])
    start = end - timedelta(days=364)
    dataset, _, receipt = import_window(files, received, {"SPY": start, "BIL": start}, end, end)
    if previous and end < previous.bars[-1].session:
        raise ValueError("Cannot roll back a paper vintage")
    receipt.update(manifest=dataset.manifest, published_at_utc=published,
                   overlap=vintages.overlap(previous, dataset, settings) if previous else None)
    return dataset, receipt


def advance(state, plan, auth, settings, request, dataset):
    """Deterministic reducer for one ordered receipt, including missed weeks."""
    at = datetime.fromisoformat(request["at"])
    received = datetime.fromisoformat(request["received"])
    if state["closed"] or not datetime.fromisoformat(auth["authorized"]) <= received <= at:
        raise ValueError("Closed series or invalid receipt time")
    if dataset and dataset.bars[-1].first_seen_at_utc > at:
        raise ValueError("Cannot backdate an observation")
    if request["close"] and not request["only"]:
        raise ValueError("Closure requires --reconcile-only")
    short = auth["verdict"] != "extend_paper"
    with localcontext(prec=50):
        marks = reconcile(state, dataset, settings) if dataset else []
    misses, target, deferred = [], None, None
    for week in plan["schedule"][state["next_week"] - 1:]:
        if short and (state["pending"] or state["last"]):
            break
        cutoff = datetime.fromisoformat(week["cutoff"])
        if at > cutoff:
            misses.append(week["week"])
            state["next_week"] += 1
            if short and week["week"] == 2:
                state["closed"] = True
                break
            continue
        if request["only"] or at < datetime.fromisoformat(week["opens"]) or not dataset:
            break
        signal = date.fromisoformat(week["signal"])
        if state["pending"] or dataset.bars[-1].session != signal:
            # Preserve older fills and due misses without issuing a stale decision.
            deferred = "Prior target awaits its fill" if state["pending"] else "Stale endpoint for scheduled commitment"
            if not marks and not misses:
                raise ValueError(deferred)
            break
        session = DecisionSession(signal, cutoff, date.fromisoformat(week["fill"]))
        decision, = trend_decisions(dataset.bars, [session], settings)
        target = dict(run=request["run"], week=week["week"], target=decision.target_symbol,
                      previous=state["holding"], fill=session.fill_session, signal=signal, cutoff=cutoff,
                      close=decision.signal_adjusted_close, mean=decision.trailing_mean, at=at,
                      snapshot=dataset.manifest.snapshot_sha256)
        state.update(next_week=week["week"] + 1, pending=target)
        break
    if request["close"]:
        if state["pending"] or (state["last"] and not dataset) or (not state["last"] and not state["closed"]):
            raise ValueError("Reconcile outstanding fills and marks before closure")
        if not short and state["last"]:
            overdue = [date.fromisoformat(w["signal"]) for w in plan["schedule"]
                       if datetime.fromisoformat(w["cutoff"]) < at]
            if overdue and state["last"] < overdue[-1]:
                raise ValueError("Missing marks for elapsed paper weeks")
        state["closed"] = True
    if short and state["last"] and not state["pending"]:
        state["closed"] = True
    if not (marks or misses or target or state["closed"] or request["only"] and dataset):
        raise ValueError("No due miss or eligible new commitment")
    return dict(marks=marks, missed=misses, commitment=target, deferred=deferred, state=state.copy())


def rebuild(home, plan, auth, settings, chain, *, recovering=None):
    state, previous, prior_at = initial(), None, auth["authorized"]
    prefix = []
    for ref in chain:
        run = run_path(home, ref["run"])
        if recovering and ref == chain[-1]:
            receipt = recovering
        else:
            receipt = _completed_receipt(run)
        if (receipt["operation"] != "observe" or receipt["stage"] != PAPER or receipt["freeze"] != plan["freeze"]
                or receipt["data_kind"] != MARKET or receipt["provenance"] != plan["provenance"]):
            raise ValueError("Unexpected paper parent")
        files = _verified_files(run, receipt)
        if ref["hash"] != digest(files["manifest.json"]) or ref["hash"] != receipt["snapshot_sha256"]:
            raise ValueError("Broken paper hash chain")
        manifest = json.loads(files["manifest.json"])
        request = manifest["request"]
        if receipt["parent"] != (prefix[-1]["run"] if prefix else auth["release"]):
            raise ValueError("Paper parent diverged from the recorded order")
        if (manifest["parents"] != prefix or manifest["authorization"] != auth or ref["run"] != request["run"]
                or datetime.fromisoformat(request["received"]) < datetime.fromisoformat(prior_at)):
            raise ValueError("Out-of-order paper manifest")
        dataset, snapshot = read_batch(home, plan, request, previous, settings)
        event = advance(state, plan, auth, settings, request, dataset)
        rebuilt = dict(authorization=auth, parents=prefix, request=request, event=event, snapshot=snapshot)
        if json_bytes(rebuilt) != files["manifest.json"]:
            raise ValueError("Paper replay diverged")
        prior_at = request["at"]
        previous = dataset or previous
        prefix.append(ref)
    return state, previous, datetime.fromisoformat(prior_at)


def recover_tail(home, plan, auth, settings, chain, committed, requested):
    """Restore only the completion receipt for a durably journaled event."""
    if (not chain or chain[-1]["run"] != requested or requested in committed
            or committed != {ref["run"] for ref in chain[:-1]}):
        raise ValueError("Recovery requires exactly one interrupted final journal entry")
    run = run_path(home, requested)
    started = read_json(run / "01-started.json")
    if started["run_id"] != requested or (run / "02-completed.json").exists():
        raise ValueError("Invalid or already completed paper receipt")
    sha = chain[-1]["hash"]
    outcome = dict(snapshot_sha256=sha, artifacts={"manifest.json": sha}, provenance=plan["provenance"],
                   parent=chain[-2]["run"] if len(chain) > 1 else auth["release"])
    rebuild(home, plan, auth, settings, chain, recovering={**started, **outcome})
    complete(run, started, **outcome)
    return sha


def observe(args, home):
    operation = "recover-paper" if args.recover else "observe"
    with attempt(home, operation, MARKET, PAPER, freeze=args.freeze) as (run, started):
        plan, spec = frozen(home, args.freeze)
        root = authority(home)
        with (root / "claim.json").open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            claim = json.load(lock)
            release_id = claim["run_id"]
            auth = authorization(home, plan, release_id, live_claim=claim)
            settings = evaluation_settings(spec, FROZEN)
            journal = root / "weeks"
            pointers = sorted(journal.glob("*.json"))
            if any(p.name != f"{i:06}.json" for i, p in enumerate(pointers, 1)):
                raise ValueError("Missing paper journal pointer")
            chain = [read_json(p) for p in pointers]
            committed = {e["run_id"] for e in records.list_runs(home)
                         if e["operation"] == "observe" and e.get("freeze") == args.freeze and e["status"] == "completed"}
            if args.recover:
                if args.bundle or args.through or args.reconcile_only or args.close:
                    raise ValueError("Recovery cannot accept a new observation")
                sha = recover_tail(home, plan, auth, settings, chain, committed, args.recover)
                complete(run, started, parent=args.recover, snapshot_sha256=sha)
                print(f"Recovered paper receipt {args.recover} · snapshot {sha}")
                return
            if chain and chain[-1]["run"] not in committed:
                raise ValueError("Check interrupted paper receipt with --recover " + chain[-1]["run"])
            if committed != {item["run"] for item in chain}:
                raise ValueError("Paper journal and archive diverged. Review recovery before continuing")
            state, previous, prior_at = rebuild(home, plan, auth, settings, chain)
            if state["closed"]:
                raise ValueError("Paper series is closed")
            files = read_bundle(args.bundle, records.now()) if args.bundle else {}
            received = records.now()
            if received < prior_at or bool(args.through) != bool(files):
                raise ValueError("Provide --bundle and --through together and use a monotonic receipt clock")
            request = dict(run=run.name, received=received.isoformat(), only=args.reconcile_only,
                           close=args.close, objects=vintages.store(home, files), through=args.through)
            record(run / "batch.json", request)
            dataset, snapshot = read_batch(home, plan, request, previous, settings)
            if _provenance() != plan["provenance"]:
                raise ValueError("Frozen checkout changed")
            request["at"] = records.now().isoformat()
            event = advance(state, plan, auth, settings, request, dataset)
            body = json_bytes(dict(authorization=auth, parents=chain, request=request, event=event, snapshot=snapshot))
            hashes = publish(run, {"manifest.json": body})
            deadline = event["commitment"]["cutoff"] if event["commitment"] else None
            record(journal / f"{len(chain)+1:06}.json", dict(run=run.name, hash=digest(body)), deadline=deadline)
            complete(run, started, snapshot_sha256=digest(body), artifacts=hashes, provenance=plan["provenance"],
                     parent=chain[-1]["run"] if chain else release_id)
    if event["deferred"]:
        print(f"Reconciled only. {event['deferred']}. Submit a current pair before cutoff.")
    print(f"Paper receipt {run.name} · snapshot {digest(body)} · misses {event['missed']} · "
          f"target {event['commitment'] and event['commitment']['target']} · closed {state['closed']}")


def replay(home, original, receipt, archived):
    plan, spec = frozen(home, receipt["freeze"], replay=True)
    manifest = json.loads(archived["manifest.json"])
    auth = authorization(home, plan, manifest["authorization"]["release"])
    chain = manifest["parents"] + [dict(run=original.name, hash=receipt["snapshot_sha256"])]
    rebuild(home, plan, auth, evaluation_settings(spec, FROZEN), chain)
