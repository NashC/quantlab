"""Synthetic issuer cash, component totals, and split-basis checks."""

import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from quantlab import distribution_audit as audit
from quantlab.codec import digest, json_bytes
from test_history import issuer


class AnnualTests(unittest.TestCase):
    def test_distinguish_omission_from_zero_and_keep_unrelated_discrepancies(self):
        raw = dict(dividends=[dict(date=d, amount="1") for d in ("a", "b", "c")], splits=[])
        receipt = dict(entries=[], effective_actions=dict(dividends=[dict(date="c", amount="1")], splits=[]))
        result = audit._compare(raw, receipt, {"a": Decimal(0), "c": Decimal("1.005")}, "a", "c", Decimal(1))
        self.assertEqual(result["within_half_cent"], dict(original=False, scenario=True, issuer=True))
        self.assertEqual([r["scenario_vs_issuer"] for r in result["dates"]],
                         ["EXACT", "MISSING_ISSUER_ROW", "DIFFERENT"])
        receipt["entries"].append(dict(kind="split", date="b"))
        with self.assertRaisesRegex(ValueError, "share basis"):
            audit._compare(raw, receipt, {"a": Decimal(1)}, "a", "c", Decimal(1))

    def test_full_fiscal_window_pinned_workbook_and_exact_components(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            objects = home / "history" / "objects"
            objects.mkdir(parents=True)
            book = (issuer(home / "issuer", "XHB") / "distributions.xlsx").read_bytes()
            sha = digest(book)
            (objects / sha).write_bytes(book)
            day = "2024-01-03"
            original = dict(bars=[dict(date="2023-12-29"), dict(date="2024-12-31")],
                            dividends=[dict(date=day, amount="1")], splits=[])
            raw = json_bytes(dict(XHB=original))
            (objects / digest(raw)).write_bytes(raw)
            record = dict(symbol="XHB", normalized_sha256=digest(raw),
                          entries=[dict(kind="cash", date=day, status="CORRECTED",
                                        sources=[dict(type="issuer", sha256=sha)])],
                          effective_actions=dict(dividends=[dict(date=day, amount="0.75")], splits=[]))
            with patch.object(audit.action_corrections, "replay", return_value=record):
                end = date(2024, 12, 31)
                result = audit.audit(home, "id", sha, end, "0.75")
                self.assertEqual(result["first"], "2024-01-01")
                self.assertEqual(result["totals"]["issuer"], Decimal("0.75"))
                self.assertEqual(result["status"], "REVIEW")
                self.assertFalse(result["research_authorized"])
                for key, through, total in (("f"*64, end, "0.75"), (sha, end, "NaN"),
                                            (sha, date(2024, 12, 30), "0.75"),
                                            (sha, date(2024, 6, 30), "0.75")):
                    with self.assertRaises(ValueError):
                        audit.audit(home, "id", key, through, total)
