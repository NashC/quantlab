"""Offline P18 eligibility for fixed P17 requests, without portfolio simulation."""

from copy import deepcopy
from pathlib import Path
from tempfile import NamedTemporaryFile

import duckdb

from quantlab import explore, explore_inputs, explore_variants as variants, world_clean_dataset as clean
from quantlab import world_quality, world_trade_dates
from quantlab.codec import digest, json_bytes
from quantlab.historian import KINDS, require


def _scope(request):
    _, addresses, sessions = variants._configuration(request)
    selected = set(request["benchmark"]["weights"]) | set(request["portfolio"]["weights"])
    require(len(selected) == len(addresses), "Remove funds with zero weight in both portfolios")
    return addresses, sessions


def _unavailable(database, report, errors):
    """Distinguish a missing response from a response with zero rows, even if no export exists."""
    if not errors:
        return {}
    details = {}
    with duckdb.connect(str(database), read_only=True, config=clean.CONFIG) as db:
        db.begin()
        checkpoint = world_trade_dates.verified_checkpoint(db, report)
        checkpoint["receipt_lineage_sha256"], _ = world_quality.receipt_lineage(db, through=checkpoint["responses"])
        require(json_bytes(checkpoint) == json_bytes(report["checkpoint"]), "Different receipt history")
        for address, reason in errors.items():
            rows = dict(db.execute("SELECT kind,source_rows FROM receipts WHERE market=? AND code=?",
                                   address.split(":")).fetchall())
            findings = world_quality.rows(db, """
                SELECT severity,kind,reason,occurrences,detail FROM findings
                WHERE market=? AND code=? ORDER BY severity,kind,reason,occurrences,detail
            """, address.split(":"))
            missing = [kind for kind in KINDS if kind not in rows]
            blockers = [reason]
            if missing:
                blockers.append("Missing responses for " + ", ".join(missing))
            for finding in findings:
                if finding["severity"] == "BLOCK" and finding["reason"] != "pending":
                    reason = finding["reason"].replace("_", " ")
                    blockers.append(f"{finding['kind']} {reason} ({finding['occurrences']}), "
                                    f"first example {finding['detail']}")
            details[address] = dict(blockers=blockers, warnings=[], source_findings=findings,
                                    response_rows=rows, missing_endpoints=missing,
                                    empty_endpoints=[kind for kind in KINDS if rows.get(kind) == 0])
    return details


def _window_hash(histories, sessions):
    """Track scoped observations independently of global checkpoints and receipt metadata."""
    first, last = sessions[0], sessions[-1]

    def values(row):
        return {k: v for k, v in row.items() if k not in {"receipt", "ordinal", "sha256"}}

    scope = {}
    for history in histories:
        prices = [values(r) for r in history["prices"] if r["session"] and first <= r["session"] <= last]
        excluded = [dict(reason=e["reason"], price=values(e["original"])) for e in history["exclusions"]
                    if first <= e["original"]["session"] <= last]
        identity = {k: history["listing"].get(k) for k in ("isin", "asset_class", "currency", "venue")}
        window = dict(identity=identity, prices=prices, exclusions=excluded)
        for kind in ("distributions", "splits"):
            # The opening mark earns no actions at or before that close.
            window[kind] = [values(r) for r in history[kind] if r["ex_date"] and first < r["ex_date"] <= last]
        scope[f"{history['market']}:{history['code']}"] = window
    return digest(json_bytes(dict(sessions=sessions, observations=scope)))


def _inspect(bundle, addresses, sessions, checkpoint, unavailable, *, shared=False):
    """A subset can diagnose peers of unavailable ETFs but can never authorize that study."""
    instruments = {a: unavailable[a] for a in addresses if a in unavailable}
    complete = not instruments
    common, limitations, window_hash, quality_hash = 0, [], None, None
    if bundle is not None:
        data, inputs = explore_inputs.read_bundle(bundle)
        require(json_bytes(data["checkpoint"]) == json_bytes(checkpoint), "Readiness checkpoint changed")
        expected = [a for a in addresses if a not in instruments]
        if shared:
            # The ephemeral monitor verifies the union once. Never let a peer's
            # listing, missing sessions, or events affect a different study.
            histories = [h for h in data["histories"] if f"{h['market']}:{h['code']}" in expected]
            data = dict(data, histories=histories, scope=[a for a in data["scope"] if a in expected])
        require(data["scope"] == expected, "Readiness scope changed")
        diagnostics, panel = explore.inspect_panel(data, sessions)
        explore.describe_inputs(diagnostics, inputs)
        quality_hash = inputs["quality_sha256"]
        limitations = diagnostics["limitations"]
        if complete:
            common = len(diagnostics["common_sessions"])
            window_hash = _window_hash(data["histories"], sessions)
        instruments.update(diagnostics["instruments"])
        for history in data["histories"]:
            item = instruments[f"{history['market']}:{history['code']}"]
            item.update(response_rows={r["kind"]: r["source_rows"] for r in history["receipts"]},
                        missing_endpoints=[], retained_span=history["retained_span"], counts=history["counts"])
        require(diagnostics["state"] == "BLOCKED" or set(panel) == {h["code"] for h in data["histories"]},
                "Incomplete readiness panel")
    if not complete:
        limitations.append("No complete pin. Common sessions count only closes verified for every requested ETF.")
    require(set(instruments) == set(addresses), "Missing readiness diagnostics")

    def messages(key):
        return [f"{a}: {message}" for a in addresses for message in instruments[a][key]]

    blockers = messages("blockers")
    return dict(state="BLOCKED" if blockers else "READY", research_authorized=False,
                start=sessions[0], through=sessions[-1], calendar="XNYS", addresses=addresses,
                bundle_sha256=bundle.name if complete else None, quality_sha256=quality_hash, window_sha256=window_hash,
                expected_sessions=len(sessions), common_sessions=common, instruments=instruments,
                blockers=blockers, warnings=messages("warnings"), limitations=limitations)


def assess(root: Path, plans: dict[str, dict], *, database: Path, quality: Path, shared=False) -> dict:
    """Bind all named studies to a single quality snapshot. Integrity failures abort the batch."""
    require(isinstance(plans, dict) and plans and all(isinstance(k, str) and k.strip() for k in plans),
            "Choose at least one named study")
    plans = deepcopy(plans)
    scopes = {key: _scope(request) for key, request in plans.items()}
    variants._folder(explore_inputs.private_output(root), create=True)
    pins = variants._folder(root / "pins", create=True)
    bundles, errors = {}, {}
    # Freeze even the lag metadata if QA is refreshed while we check multiple scopes.
    with NamedTemporaryFile(dir=root) as frozen:
        raw = explore_inputs._read(quality, clean.MAX_ARTIFACT_BYTES)
        frozen.write(raw)
        frozen.flush()
        snapshot = Path(frozen.name)
        report = world_quality.read_snapshot(snapshot)["report"]
        require(report["report_version"] == world_quality.VERSION and report["projection_verified"] is True
                and report["research_authorized"] is False, "Expected a verified exploratory quality snapshot")
        checkpoint = report["checkpoint"]
        # Manual research keeps exact, independently replayable per-study pins.
        # A score-free check discards its files and needs only one joint export.
        groups = [addresses for addresses, _ in scopes.values()]
        if shared:
            groups = [sorted({a for addresses in groups for a in addresses})]
        for addresses in groups:
            remaining = tuple(a for a in addresses if a not in errors)
            while remaining and remaining not in bundles:
                try:
                    bundles[remaining] = explore_inputs.pin(database, snapshot, pins, addresses=list(remaining),
                                                           expected_checkpoint=checkpoint)
                except clean.UnusableHistory as exc:
                    require(exc.address in remaining, "Unrelated history failure")
                    errors[exc.address] = str(exc)
                    remaining = tuple(a for a in remaining if a != exc.address)

    unavailable = _unavailable(database, report, errors)
    studies = {}
    quality_hash = digest(raw)
    for key, (addresses, sessions) in scopes.items():
        remaining = tuple(a for a in addresses if a not in errors)
        bundle = None
        if remaining:
            bundle = next(iter(bundles.values())) if shared else bundles[remaining]
        row = _inspect(bundle, addresses, sessions, checkpoint, unavailable, shared=shared)
        require(bundle is None or row["quality_sha256"] == quality_hash, "Readiness quality snapshot changed")
        row.update(quality_sha256=quality_hash, request_sha256=digest(json_bytes(plans[key])))
        studies[key] = row
    return dict(schema=1, research_authorized=False, checkpoint=checkpoint, quality_sha256=quality_hash,
                database_state=report["database_state"], projection_lag_receipts=report["projection_lag_receipts"],
                studies=studies)


def replay(root: Path, request: dict, row: dict, *, expected_checkpoint: dict) -> dict:
    """Rebuild an entire pinned study's readiness using only its immutable local files."""
    identifier = row["bundle_sha256"]
    require(isinstance(identifier, str) and variants._HASH.fullmatch(identifier), "Expected a complete local pin")
    bundle = variants._folder(variants._folder(root) / "pins") / identifier
    rebuilt = _inspect(bundle, *_scope(request), expected_checkpoint, {})
    rebuilt["request_sha256"] = digest(json_bytes(request))
    require(json_bytes(rebuilt) == json_bytes(row), "Readiness differs from replay")
    return rebuilt
