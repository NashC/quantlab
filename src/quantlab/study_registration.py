"""Owner registration for the retrospective equity and Treasury comparison."""

import json
import re
from datetime import datetime, timedelta
from pathlib import Path

from quantlab.codec import digest, json_bytes
from quantlab.history import _blob, _directory, _store, _writer
from quantlab.history_release import _unique_fields, verify_release
from quantlab.records import now

WEIGHTS = {
    "candidate": {"SPY": "0.6", "IEF": "0.2", "BIL": "0.2"},
    "passive": {"SPY": "0.8", "BIL": "0.2"},
    "equity": {"SPY": "1"},
    "defensive": {"SPY": "0.6", "BIL": "0.4"},
}
STRESS_WINDOWS = {
    "Financial crisis": ("2007-10-09", "2009-03-09"),
    "COVID-19 selloff": ("2020-02-19", "2020-03-23"),
    "Calendar 2022": ("2021-12-31", "2022-12-30"),
}
FIRST = "2007-05-30"
LAST = "2026-12-11"
DOCUMENT = Path(__file__).resolve().parents[2] / "PORTFOLIO_STUDY.md"
SYMBOLS = sorted({symbol for weights in WEIGHTS.values() for symbol in weights})
OWNER_FIELDS = ("owner_prior", "decision_this_could_change", "prior_knowledge_and_trials",
                "personal_data_access_basis")


def protocol() -> dict:
    """Materialize the reviewable, versioned mandate with its written accounting rules."""
    return dict(
        study="treasury-substitution-v1", design="retrospective", first_session=FIRST,
        last_session=LAST, symbols=list(SYMBOLS), weights={k: dict(v) for k, v in WEIGHTS.items()},
        rebalance="buy_and_hold",
        starting_cash_usd="10000", primary_fee_bp="5", sensitivity_fee_bp="15",
        primary_comparison=["candidate", "passive"], min_drawdown_relief="0.05",
        max_growth_cost="0.01", rolling_sessions=252, stress_windows=dict(STRESS_WINDOWS),
        document_sha256=digest(DOCUMENT.read_bytes()),
    )


def template() -> dict:
    rules = protocol()
    return dict(schema_version=1, decision="draft", protocol=rules, protocol_sha256=digest(json_bytes(rules)),
                recorded_at_utc="", release_sha256="", **dict.fromkeys(OWNER_FIELDS, ""))


def _timestamp(value):
    if not isinstance(value, str):
        raise ValueError("Expected a dated UTC registration")
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() != timedelta(0):
        raise ValueError("Expected a dated UTC registration")
    return stamp


def _validate(raw: bytes, filed_at: datetime) -> dict:
    owner = json.loads(raw, object_pairs_hook=_unique_fields)
    expected = template()
    if (not isinstance(owner, dict) or owner.keys() != expected.keys()
            or type(owner["schema_version"]) is not int or owner["schema_version"] != 1
            or owner["decision"] != "register"):
        raise ValueError("Complete the study template and explicitly set decision to register")
    if (json_bytes(owner["protocol"]) != json_bytes(expected["protocol"])
            or owner["protocol_sha256"] != expected["protocol_sha256"]):
        raise ValueError("Study terms differ from the current protocol")
    if any(not isinstance(owner[k], str) or not owner[k].strip() for k in OWNER_FIELDS):
        raise ValueError("Supply all four owner statements before registration")
    release_id = owner["release_sha256"]
    if not isinstance(release_id, str) or not re.fullmatch("[0-9a-f]{64}", release_id):
        raise ValueError("Supply the exact approved release ID")
    if not _timestamp(owner["recorded_at_utc"]) <= filed_at <= now():
        raise ValueError("Owner and registration timestamps must be ordered and in the past")
    return owner


def _release(home, owner, evidence):
    key = owner["release_sha256"]
    release = verify_release(home, key, evidence=evidence)
    if (release["first_session"] != FIRST or release["last_session"] != LAST
            or not set(SYMBOLS).issubset(release["symbols"])):
        raise ValueError("The approved release must cover the study funds and exact study dates")
    if _timestamp(release["approved_at_utc"]) > _timestamp(owner["recorded_at_utc"]):
        raise ValueError("Record the owner decision after approving the specified release")
    return release


def _receipt(raw, owner, filed_at):
    return dict(schema_version=1, purpose="market_study_registration", owner_sha256=digest(raw),
                filed_at_utc=filed_at, release_sha256=owner["release_sha256"],
                protocol_sha256=owner["protocol_sha256"], **owner["protocol"])


def _read_registration(root, key):
    raw = _blob(root / "registrations", key)
    saved = json.loads(raw)
    if not isinstance(saved, dict) or saved.get("purpose") != "market_study_registration":
        raise ValueError("Invalid market study registration")
    statement = _blob(root / "objects", saved["owner_sha256"])
    filed_at = _timestamp(saved["filed_at_utc"])
    owner = _validate(statement, filed_at)
    rebuilt = _receipt(statement, owner, filed_at)
    if json_bytes(rebuilt) != raw:
        raise ValueError("Study registration replay differs from its archived receipt")
    _blob(root / "objects", rebuilt["document_sha256"])
    return dict(registration_sha256=key, recorded_at_utc=owner["recorded_at_utc"], **rebuilt), owner


def register(home: Path, path: Path, evidence: Path) -> dict:
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected a regular private study registration file")
    raw = path.read_bytes()
    owner = _validate(raw, now())
    _release(home, owner, evidence)
    with _writer(home, "registrations") as directory:
        # A retried command must preserve the first filing time. Compare exact
        # owner bytes so that a newly dated decision remains a distinct record.
        owner_id = digest(raw)
        for entry in sorted(directory.iterdir()):
            if re.fullmatch("[0-9a-f]{64}", entry.name):
                prior = json.loads(_blob(directory, entry.name))
                if not isinstance(prior, dict) or prior.get("purpose") != "market_study_registration":
                    raise ValueError("Invalid archived study registration")
                if prior["owner_sha256"] == owner_id:
                    return _read_registration(directory.parent, entry.name)[0]
        receipt = _receipt(raw, owner, now())
        document = DOCUMENT.read_bytes()
        if digest(document) != receipt["document_sha256"]:
            raise ValueError("Written study protocol changed during registration")
        key, _ = _store(directory, receipt, [{"owner": raw, "protocol": document}])
        return dict(registration_sha256=key, recorded_at_utc=owner["recorded_at_utc"], **receipt)


def verified_inputs(home: Path, key: str, evidence: Path) -> tuple[dict, dict]:
    root = _directory(home / "history")
    registration, owner = _read_registration(root, key)
    return registration, _release(home, owner, evidence)
