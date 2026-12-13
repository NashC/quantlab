"""Run and replay a comparison on the pinned invented portfolio scenario."""

import json
import tomllib
from argparse import ArgumentParser
from datetime import date
from decimal import Decimal
from pathlib import Path
from platform import python_version
from re import fullmatch

from quantlab.codec import digest, json_bytes
from quantlab.contracts import DataKind, ValidatedDataset
from quantlab.dashboard.builder import SYNTHETIC_SEED, synthetic_dataset
from quantlab.portfolio import Rebalance, simulate_portfolio
from quantlab.records import record

DATASET = "synthetic-portfolio-v1"
_SPEC_FIELDS = {
    "schema_version", "study", "dataset", "snapshot_sha256", "first_session",
    "last_session", "starting_cash_usd", "fee_basis_points_per_leg", "portfolios",
}
_PORTFOLIO_FIELDS = {"label", "rebalance", "weights"}
_CODE_FILES = (
    "calendar.py", "codec.py", "contracts.py", "dashboard/builder.py",
    "portfolio.py", "portfolio_study.py", "validate.py",
)


def _dataset_identity(dataset: ValidatedDataset) -> dict:
    manifest = dataset.manifest
    if manifest.data_kind is not DataKind.SYNTHETIC:
        raise ValueError("Portfolio studies require the built-in synthetic dataset")
    return {
        "dataset": DATASET,
        "seed": SYNTHETIC_SEED,
        "snapshot_sha256": manifest.snapshot_sha256,
        "data_kind": manifest.data_kind,
        "normalized_sha256": manifest.normalized_sha256,
        "source_sha256": manifest.source_sha256,
        "calendar": manifest.calendar,
        "calendar_version": manifest.calendar_version,
        "first_session": dataset.bars[0].session,
        "last_session": dataset.bars[-1].session,
    }


def _parse(spec_text: str) -> dict:
    spec = tomllib.loads(spec_text, parse_float=Decimal)
    if spec.keys() != _SPEC_FIELDS or type(spec["schema_version"]) is not int or spec["schema_version"] != 1:
        raise ValueError("Use the complete version 1 portfolio study schema")
    if not isinstance(spec["study"], str) or not fullmatch(r"[a-z][a-z0-9_-]{0,63}", spec["study"]):
        raise ValueError("Expected a study identifier made of lowercase letters, digits, underscores or hyphens")
    if spec["dataset"] != DATASET:
        raise ValueError("Portfolio studies require the built-in synthetic dataset")
    first, last = spec["first_session"], spec["last_session"]
    if type(first) is not date or type(last) is not date or first >= last:
        raise ValueError("Use two ordered TOML dates spanning at least one return interval")
    portfolios = spec["portfolios"]
    if not isinstance(portfolios, dict) or len(portfolios) < 2:
        raise ValueError("Supply at least two portfolio tables")
    for key, mandate in portfolios.items():
        if (not fullmatch(r"[a-z][a-z0-9_-]{0,63}", key) or not isinstance(mandate, dict)
                or mandate.keys() != _PORTFOLIO_FIELDS):
            raise ValueError("Each portfolio requires an identifier, label, rebalance and weights")
        label = mandate["label"]
        if not isinstance(label, str) or not label or label != label.strip():
            raise ValueError("Each portfolio requires a nonempty label")
        if not isinstance(mandate["weights"], dict):
            raise ValueError("Portfolio weights must be a TOML table")
    return spec


def _decimal(value) -> Decimal:
    if type(value) not in (int, Decimal):
        raise ValueError("Use TOML integers or decimals for cash, fees and weights")
    return Decimal(value)


def _study(spec_text: str, *, ledger_for: str | None = None) -> tuple[dict, bytes | None]:
    spec = _parse(spec_text)
    if ledger_for is not None and ledger_for not in spec["portfolios"]:
        raise ValueError("Portfolio identifier is absent from the archived study")
    dataset = synthetic_dataset()
    identity = _dataset_identity(dataset)
    if spec["snapshot_sha256"] != identity["snapshot_sha256"]:
        raise ValueError("Study snapshot does not match the generated scenario")

    assumptions = dict(
        first_session=spec["first_session"], last_session=spec["last_session"],
        starting_cash_usd=_decimal(spec["starting_cash_usd"]),
        fee_basis_points_per_leg=_decimal(spec["fee_basis_points_per_leg"]),
    )
    results = {}
    selected_ledger = None
    for key, mandate in sorted(spec["portfolios"].items()):
        if not isinstance(mandate["rebalance"], str):
            raise ValueError("Portfolio rebalance must be a supported mode")
        result = simulate_portfolio(
            dataset, {symbol: _decimal(weight) for symbol, weight in mandate["weights"].items()},
            frequency=Rebalance(mandate["rebalance"]), **assumptions,
        )
        ledger = json_bytes(result.ledger)
        if key == ledger_for:
            selected_ledger = ledger
        results[key] = dict(
            label=mandate["label"], rebalance=result.frequency, weights=dict(result.target_weights),
            sessions=len(result.ledger), ending_wealth_usd=result.ending_wealth_usd,
            cagr=result.cagr, max_drawdown=result.max_drawdown, turnover=result.turnover,
            fees_usd=result.fees_usd, ledger_sha256=digest(ledger),
        )

    package = Path(__file__).resolve().parent
    software = {name: digest((package / name).read_bytes()) for name in _CODE_FILES}
    lock = package.parents[1] / "uv.lock"
    lock_sha256 = digest(lock.read_bytes()) if lock.is_file() else None
    receipt = dict(
        schema_version=1, study=spec["study"], snapshot=identity, assumptions=assumptions,
        spec_toml=spec_text, spec_sha256=digest(spec_text.encode("utf-8")),
        python_version=python_version(), code_sha256=software, lock_sha256=lock_sha256, results=results,
    )
    return receipt, selected_ledger


def _receipt_path(home: Path, key: str) -> Path:
    if not fullmatch(r"[a-f0-9]{64}", key):
        raise ValueError("Expected a full SHA-256 portfolio study ID")
    directory = home / "portfolio-studies"
    if directory.is_symlink():
        raise ValueError("Use a regular portfolio study archive directory")
    return directory / f"{key}.json"


def _receipt_bytes(path: Path, key: str) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise ValueError("Missing portfolio study receipt or unexpected link")
    saved = path.read_bytes()
    if digest(saved) != key:
        raise ValueError("Portfolio study receipt hash mismatch")
    return saved


def run_study(home: Path, spec_bytes: bytes) -> tuple[str, dict]:
    receipt, _ = _study(spec_bytes.decode("utf-8"))
    canonical = json_bytes(receipt)
    key = digest(canonical)
    path = _receipt_path(home, key)
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        record(path, receipt)
    except FileExistsError:
        if _receipt_bytes(path, key) != canonical:
            raise ValueError("Portfolio study receipt differs from the reconstructed study")
    return key, receipt


def _replay(home: Path, key: str, ledger_for: str | None = None) -> tuple[dict, bytes | None]:
    saved = _receipt_bytes(_receipt_path(home, key), key)
    receipt = json.loads(saved)
    if not isinstance(receipt, dict) or not isinstance(receipt.get("spec_toml"), str):
        raise ValueError("Malformed portfolio study receipt")
    rebuilt, ledger = _study(receipt["spec_toml"], ledger_for=ledger_for)
    if json_bytes(rebuilt) != saved:
        raise ValueError("Portfolio study replay differs from the archived receipt")
    return rebuilt, ledger


def replay_study(home: Path, key: str) -> dict:
    receipt, _ = _replay(home, key)
    return receipt


def arguments(commands) -> None:
    parser = commands.add_parser("portfolio-study", help="Run and replay fixed-weight studies on invented data")
    operations = parser.add_subparsers(dest="operation", required=True)
    operations.add_parser("dataset", help="Print the built-in synthetic snapshot identity and dates")
    run_parser = operations.add_parser("run", help="Publish a content-addressed portfolio study receipt")
    run_parser.add_argument("spec", type=Path, help="TOML study settings")
    replay_parser = operations.add_parser("replay", help="Rebuild and verify an archived study")
    replay_parser.add_argument("study_sha256", help="Full study receipt hash")
    replay_parser.add_argument("--ledger", metavar="PORTFOLIO", help="Print one verified portfolio ledger as JSON")


def run(args, home: Path | None) -> None:
    if args.operation == "dataset":
        print(json_bytes(_dataset_identity(synthetic_dataset())).decode(), end="")
        return
    if home is None:
        raise ValueError("Set QL_HOME to a private archive directory")
    if args.operation == "run":
        key, receipt = run_study(home, args.spec.read_bytes())
    else:
        key = args.study_sha256
        receipt, ledger = _replay(home, key, args.ledger)
        if ledger is not None:
            print(ledger.decode("utf-8"), end="")
            return
    print(json_bytes(dict(
        study_sha256=key, snapshot_sha256=receipt["snapshot"]["snapshot_sha256"],
        results=receipt["results"],
    )).decode(), end="")
