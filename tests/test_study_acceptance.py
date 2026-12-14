"""Scope-specific triage cannot promote a staged capture or grant approval."""

import io
import json
import unittest
from fractions import Fraction
from unittest.mock import patch
from zipfile import ZipFile

import test_pilot_refresh as fixtures
from quantlab import history_inventory, research_dataset, study_acceptance as policy, warehouse_pin
from quantlab.codec import digest, json_bytes
from quantlab.history import capture
from test_history_qualification import DAYS, END, STARTS, paired


class AcceptanceTests(unittest.TestCase):
    def setUp(self):
        fixture = fixtures.RefreshTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.home = fixture.home
        self.events = fixture.pilot.issuer
        self.inputs = dict(snapshot=fixture.delivery(), references=[fixture.secondary],
                           symbols=["SPY", "BIL", "IEF"], start=DAYS[0], through=DAYS[-1], profile="buy_and_hold")

    def check(self, **changes):
        return policy.assess(self.home, self.events, **(self.inputs | changes))

    def staged(self):
        folder = self.home / "staging"
        folder.mkdir()
        for mode in ("raw", "adj"):
            suffix = f"_day_{mode}_{DAYS[0]}_{END}"
            with ZipFile(folder / ("BIL_IEF_SPY" + suffix + ".zip"), "w") as z:
                for s in self.inputs["symbols"]:
                    p = 100 + list(STARTS).index(s)
                    z.writestr(s + suffix + ".csv", "date,open,high,low,close,volume\n" + "".join(
                        f"{day},{p},{p},{p},{p},10\n" for day in DAYS))
        return history_inventory.stage(self.home, folder, END)[0]

    def test_replay_binds_scope_and_no_owner_actions(self):
        def inventory():
            return {path: digest(path.read_bytes()) for path in self.home.rglob("*") if path.is_file()}
        before = inventory()
        expected = research_dataset.assemble(self.home, self.events, **self.inputs)[0]
        result = self.check()
        self.assertEqual(result["snapshot_tier"], "RESEARCH_QUALIFIED")
        self.assertEqual(result["research"]["qualification_sha256"], digest(json_bytes(expected)))
        self.assertEqual(result["research"]["policy"]["limit_bp"], "1")
        self.assertEqual(result["research"]["exposure"]["SPY"]["conditional_hold"]["terminal_relative_bp"],
                         "0.000000")
        self.assertIsNone(result["treasury_preflight"])
        self.assertFalse(result["research_authorized"] or result["production_authorized"])
        self.assertEqual(result["production"]["status"], "UNSUPPORTED")
        periodic = self.check(profile="periodic")
        self.assertEqual(periodic["research"]["policy"]["limit_bp"], "0.5")
        self.assertIsNone(periodic["research"]["exposure"]["SPY"]["conditional_hold"])
        self.assertNotEqual(periodic["research"]["qualification_sha256"], result["research"]["qualification_sha256"])
        self.assertEqual(inventory(), before)

    def test_no_substitution_even_with_complete_staged_pair(self):
        snapshot = capture(self.home, "Marilux", [paired(self.home / "other", ("BIL", "SPY"))], END)[0]
        base = self.check(snapshot=snapshot)
        result = self.check(snapshot=snapshot, paired_inventory=self.staged())
        self.assertEqual(result["snapshot_tier"], "BLOCKED")
        self.assertEqual(result["exploratory"]["reference"]["usable_symbols"], ["BIL", "IEF", "SPY"])
        self.assertEqual(result["exploratory"]["snapshot"]["usable_symbols"], ["BIL", "SPY"])
        self.assertEqual(result["research"], base["research"])
        self.assertTrue(result["research"]["blockers"])
        self.assertIsNone(result["research"]["exposure"]["IEF"])
        self.assertEqual(result["staged"]["tier"], "EXPLORATORY")
        self.assertEqual(result["staged"]["qualification"], "UNQUALIFIED")
        self.assertIsNone(result["staged"]["exposure"]["IEF"]["conditional_hold"])

    def test_action_gaps_prevent_hold_calculations_without_removing_raw_diagnostics(self):
        path = self.events / "evidence.json"
        record = json.loads(path.read_bytes())
        del record["funds"]["SPY"]["splits"]
        path.write_bytes(json_bytes(record))
        result = self.check()
        self.assertEqual(result["snapshot_tier"], "EXPLORATORY")
        self.assertEqual(result["research"]["status"], "BLOCKED")
        self.assertTrue(any("splits" in item for item in result["research"]["blockers"]))
        self.assertIsNone(result["research"]["exposure"]["SPY"]["conditional_hold"])
        self.assertFalse(result["research_authorized"])

    def test_mis_scoped_or_changed_evidence_stops_the_check(self):
        with self.assertRaisesRegex(ValueError, "Treasury scope"):
            self.check(inventory="other", paired_inventory="pair", reference_splits=True)
        with self.assertRaisesRegex(ValueError, "require SPY"):
            self.check(symbols=["SPY"], paired_inventory="pair")
        with patch.object(policy.close_uncertainty, "investigate", return_value={"qualification_sha256": "changed"}):
            with self.assertRaisesRegex(ValueError, "Qualification changed"):
                policy._staged_bounds(self.home, self.events, dict(inputs=self.inputs), "other", "pair")
        (self.home / "history" / "snapshots" / self.inputs["snapshot"]).write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            self.check()

    def test_staged_cli_exits_blocked_even_if_snapshot_passes(self):
        args = ["study_acceptance", "--home", str(self.home), "--snapshot", self.inputs["snapshot"],
                "--reference", self.inputs["references"][0], "--events", str(self.events), "--through", DAYS[-1],
                "--paired-inventory", self.staged()]
        with patch("sys.argv", args), patch("sys.stdout", new=io.StringIO()) as output, \
                self.assertRaises(SystemExit) as exc:
            policy.main()
        self.assertEqual(exc.exception.code, 2)
        result = json.loads(output.getvalue())
        self.assertEqual(result["research"]["status"], "PASS")
        self.assertEqual(result["staged"]["qualification"], "UNQUALIFIED")

    def test_warehouse_pin_replays_only_its_exact_mandate(self):
        selection = dict.fromkeys(self.inputs["symbols"], self.inputs["references"][0])
        record = warehouse_pin.bind(self.home, selection, self.inputs["symbols"], *DAYS, "buy_and_hold")
        result = self.check(references=None, warehouse=record)
        self.assertEqual(result["inputs"]["warehouse"], record)
        self.assertEqual(result["research"]["reference_by_symbol"], selection)
        with self.assertRaisesRegex(ValueError, "warehouse pin"):
            self.check(warehouse=record)
        with self.assertRaisesRegex(ValueError, "different scope"):
            self.check(references=None, warehouse=record, profile="periodic")

    def test_invalid_pin_withholds_cli_report(self):
        pin = self.home / "broken.json"
        pin.write_text("{}")
        args = ["study_acceptance", "--home", str(self.home), "--snapshot", self.inputs["snapshot"],
                "--events", str(self.events), "--warehouse-pin", str(pin)]
        with patch("sys.argv", args), patch("sys.stdout", new=io.StringIO()) as output, \
                patch("sys.stderr", new=io.StringIO()) as errors, self.assertRaises(SystemExit) as exc:
            policy.main()
        self.assertEqual(exc.exception.code, 1)
        self.assertEqual(output.getvalue(), "")
        self.assertIn("Study acceptance failed", errors.getvalue())


class BoundsTests(unittest.TestCase):
    def test_missing_repeated_or_invalid_prices_block_raw_panel(self):
        rows = [{"date": d, "close": "100"} for d in DAYS]
        other = [dict(row, close="100.00") for row in rows]
        panel = dict(A=rows, B=other, C=[], D=rows[::-1], E=[rows[0], dict(rows[1], close="0")])
        report, values = policy._raw_panel(panel, list(panel), list(DAYS))
        self.assertEqual(values, {})
        self.assertEqual(set(report["blockers"]), panel.keys())

    def test_small_terminal_effect_does_not_clear_drawdown_or_missing_actions(self):
        days = [*DAYS, "2007-06-01"]
        raw = dict.fromkeys(days, Fraction(100))
        other = dict(raw)
        other[days[1]] = Fraction(90)
        no_data = policy._exposure(days, raw, other, None, "buy_and_hold")
        self.assertIsNone(no_data["conditional_hold"])
        rows = [dict(date=d, cash="0", split="1") for d in days]
        bounds = policy._exposure(days, raw, other, rows, "buy_and_hold")["conditional_hold"]
        screen = policy._budget(bounds, "1")
        self.assertEqual(screen["terminal_relative"]["status"], "WITHIN_BUDGET")
        self.assertEqual(screen["drawdown_change"]["status"], "INCONCLUSIVE")
        self.assertEqual(bounds["single_fund_drawdown_change_bound_bp"], "1000.000000")
        rows[1]["cash"] = "1"
        bounds = policy._exposure(days, raw, other, rows, "buy_and_hold")["conditional_hold"]
        self.assertEqual(bounds["disputed_reinvestments"], days[1:2])
        self.assertEqual(policy._budget(bounds, "1")["terminal_relative"]["status"], "INCONCLUSIVE")
        screen = policy._budget(dict(terminal_relative_bp="1.000000", drawdown_change_bound_bp="1.000001"), "1")
        self.assertEqual(screen["terminal_relative"]["status"], "WITHIN_BUDGET")
        self.assertEqual(screen["drawdown_change"]["status"], "INCONCLUSIVE")
