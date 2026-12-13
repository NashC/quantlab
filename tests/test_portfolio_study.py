"""Verify the synthetic study command, accounting and immutable receipts."""

import json
import os
import subprocess
import sys
import unittest
from datetime import date
from decimal import Context, Decimal, localcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from quantlab.codec import digest, json_bytes
from quantlab.dashboard.builder import synthetic_dataset
from quantlab.portfolio_study import replay_study, run_study

ROOT = Path(__file__).resolve().parents[1]


def _cli(home, *args):
    return subprocess.run(
        [sys.executable, "-B", "-m", "quantlab", "portfolio-study", *args],
        cwd=ROOT, env=dict(os.environ, QL_HOME=str(home)), capture_output=True, text=True,
    )


def _spec(snapshot) -> bytes:
    return f"""schema_version = 1
study = "portfolio-accounting"
dataset = "synthetic-portfolio-v1"
snapshot_sha256 = "{snapshot}"
first_session = 2022-01-03
last_session = 2022-01-12
starting_cash_usd = 10000
fee_basis_points_per_leg = 5

[portfolios.spy]
label = "SPY"
rebalance = "buy_and_hold"
weights = {{SPY = 1}}

[portfolios.mix]
label = "Passive 80/20"
rebalance = "buy_and_hold"
weights = {{SPY = 0.8, BIL = 0.2}}
""".encode()


class PortfolioStudyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dataset = synthetic_dataset()
        cls.spec = _spec(cls.dataset.manifest.snapshot_sha256)

    def test_cli_runs_and_replays_with_independently_computed_accounting(self):
        with TemporaryDirectory() as tmp:
            home = Path(tmp) / "archive"
            discover = _cli(home, "dataset")
            self.assertEqual(discover.returncode, 0, discover.stderr)
            identity = json.loads(discover.stdout)
            self.assertEqual(identity["snapshot_sha256"], self.dataset.manifest.snapshot_sha256)
            self.assertFalse(home.exists())

            spec_path = Path(tmp) / "study.toml"
            spec_path.write_bytes(self.spec)
            completed = _cli(home, "run", str(spec_path))
            self.assertEqual(completed.returncode, 0, completed.stderr)
            result = json.loads(completed.stdout)
            key = result["study_sha256"]

            receipt_file = home / "portfolio-studies" / f"{key}.json"
            saved = receipt_file.read_bytes()
            receipt = json.loads(saved)
            self.assertEqual(digest(saved), key)
            self.assertEqual(receipt["spec_toml"].encode(), self.spec)
            self.assertEqual(receipt["spec_sha256"], digest(self.spec))
            self.assertEqual(receipt["snapshot"], identity)
            self.assertEqual(receipt["lock_sha256"], digest((ROOT / "uv.lock").read_bytes()))
            mix = receipt["results"]["mix"]
            price_by_session = {}
            first, last = date(2022, 1, 3), date(2022, 1, 12)
            for bar in self.dataset.bars:
                if first <= bar.session <= last and bar.symbol in ("SPY", "BIL"):
                    price_by_session.setdefault(bar.session, {})[bar.symbol] = bar.adjusted_close
            with localcontext(Context(prec=50)):
                cash, rate = Decimal(10000), Decimal("0.0005")
                investable = cash / (1 + rate)
                prices = [row for _, row in sorted(price_by_session.items())]
                wealth = [
                    sum(investable * weight * (row[symbol] / prices[0][symbol])
                        for symbol, weight in (("BIL", Decimal("0.2")), ("SPY", Decimal("0.8"))))
                    for row in prices
                ]
                drawdown = max(1 - mark / max(cash, *wealth[:i + 1]) for i, mark in enumerate(wealth))
                reference = {
                    "ending_wealth_usd": wealth[-1], "fees_usd": rate * investable,
                    "turnover": investable / cash, "max_drawdown": drawdown,
                    "cagr": (wealth[-1] / cash) ** (Decimal("365.25") / (last - first).days) - 1,
                }
                for field, value in reference.items():
                    self.assertAlmostEqual(Decimal(mix[field]), value, delta=Decimal("1e-43"))
            self.assertEqual(mix["sessions"], len(prices))
            self.assertEqual(mix["weights"], {"SPY": "0.8", "BIL": "0.2"})
            self.assertRegex(mix["ledger_sha256"], r"^[a-f0-9]{64}$")
            self.assertNotEqual(mix["ledger_sha256"], receipt["results"]["spy"]["ledger_sha256"])

            replay = _cli(home, "replay", key)
            self.assertEqual(replay.returncode, 0, replay.stderr)
            self.assertEqual(replay.stdout, completed.stdout)
            ledger = _cli(home, "replay", key, "--ledger", "mix")
            self.assertEqual(ledger.returncode, 0, ledger.stderr)
            self.assertEqual(digest(ledger.stdout.encode()), mix["ledger_sha256"])
            rows = json.loads(ledger.stdout)
            self.assertEqual(len(rows), mix["sessions"])
            self.assertEqual(rows[-1]["wealth_after_fees_usd"], mix["ending_wealth_usd"])
            unknown = _cli(home, "replay", key, "--ledger", "absent")
            self.assertEqual(unknown.returncode, 1)
            self.assertEqual(unknown.stdout, "")
            again = _cli(home, "run", str(spec_path))
            self.assertEqual(again.returncode, 0, again.stderr)
            self.assertEqual(again.stdout, completed.stdout)
            self.assertEqual(tuple(receipt_file.parent.iterdir()), (receipt_file,))
            self.assertEqual(receipt_file.read_bytes(), saved)

    def test_market_mode_cannot_pass_or_load_an_input(self):
        with TemporaryDirectory() as tmp, patch("quantlab.portfolio_study.synthetic_dataset") as source:
            home = Path(tmp) / "archive"
            with self.assertRaisesRegex(ValueError, "built-in synthetic"):
                run_study(home, self.spec.replace(b"synthetic-portfolio-v1", b"historical-release"))
            source.assert_not_called()
            self.assertFalse(home.exists())

    def test_rejects_wrong_snapshot_and_missing_window(self):
        with TemporaryDirectory() as tmp:
            home = Path(tmp) / "archive"
            with self.assertRaisesRegex(ValueError, "snapshot does not match"):
                run_study(home, _spec("0" * 64))
            invalid_window = self.spec.replace(b"2022-01-12", b"2022-01-03")
            with self.assertRaisesRegex(ValueError, "at least one return"):
                run_study(home, invalid_window)
            self.assertFalse(home.exists())

    def test_rejects_changed_receipt_and_rehashed_result(self):
        with TemporaryDirectory() as tmp:
            home = Path(tmp)
            key, _ = run_study(home, self.spec)
            root = home / "portfolio-studies"
            original = root / f"{key}.json"
            receipt = json.loads(original.read_bytes())
            receipt["results"]["mix"]["ledger_sha256"] = "0" * 64
            changed = json_bytes(receipt)
            original.write_bytes(changed)
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                replay_study(home, key)
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                run_study(home, self.spec)

            forged_key = digest(changed)
            (root / f"{forged_key}.json").write_bytes(changed)
            with self.assertRaisesRegex(ValueError, "replay differs"):
                replay_study(home, forged_key)
            ledger = _cli(home, "replay", forged_key, "--ledger", "mix")
            self.assertEqual(ledger.returncode, 1)
            self.assertEqual(ledger.stdout, "")
            malformed = json_bytes([])
            malformed_key = digest(malformed)
            (root / f"{malformed_key}.json").write_bytes(malformed)
            with self.assertRaisesRegex(ValueError, "Malformed portfolio study receipt"):
                replay_study(home, malformed_key)
