from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from quantlab import experiment_library as index, rotation_batch
from quantlab.codec import digest, json_bytes
from quantlab.records import record


class ExperimentLibraryTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.folder = self.root / "studio-rule"
        self.folder.mkdir(mode=0o700)

    def save(self, doc):
        key = digest(json_bytes(doc))
        record(self.folder / (key + ".json"), doc)
        return key

    def packet(self, schema):
        single = schema < 3
        spec = dict(schema=1, lookback=252, fee_bp=5)
        p = dict(schema=schema, retrospective=True, research_authorized=False,
                 starting_cash_usd="10000", entry="2017-01-03", through="2025-12-31", spec=spec)
        if schema == 1:
            p.update(transfer_sha256="b"*64)
        else:
            p.update(bundle_sha256="a"*64, handoff_sha256=None, qualification_sha256="c"*64)
        if single:
            spec.update(symbol="SPY", signal="momentum", reserve="BIL", rebalance="monthly",
                        cap_pct=80, fill="next_close")
            p.update(controls=["hold", "monthly"])
        else:
            spec.update(symbols=["QQQ", "SPY"], equities=["QQQ", "SPY"], top_n=1,
                        frequency="quarterly", equity_cap_pct=70)
            p.update(controls=["equal_hold", "equal_reset"])
        summary = dict(cagr="0.06", turnover="3", max_drawdown="0.2", ledger_sha256="f"*64)
        accounts = dict.fromkeys(("strategy", "monthly", "benchmark"), summary if single else dict(summary=summary))
        if schema == 4:
            grid = rotation_batch.expand(spec)
            results = [dict(policy=dict(p, schema=3, spec=v), accounts=accounts) for v in grid]
            p.update(variants=grid)
            result = dict(policy=p, cases=results, sensitivity=[{} for _ in grid])
        else:
            result = dict(policy=p, accounts=accounts)
        plan = self.save(dict(policy=p, frozen_utc=f"2026-12-2{schema}T00:00:00+00:00",
                              creator=dict(dirty=False)))
        return dict(schema=1, research_authorized=False, plan_sha256=plan, result=result)

    def test_all_families_read_only(self):
        self.assertEqual(index.library(self.root)["rows"], [])
        keys = [self.save(self.packet(i)) for i in (1,2,3,4)]
        before = set(self.folder.iterdir())
        report = index.library(self.root)
        self.assertEqual(set(self.folder.iterdir()), before)
        self.assertNotIn(str(self.root), str(report))
        self.assertEqual(report["skipped"], 0)
        self.assertEqual([r["result_id"] for r in report["rows"]], [keys[-1]]*6 + keys[2::-1])
        self.assertEqual(report["verification"], "checksum_only")
        self.assertFalse(report["research_authorized"])
        self.assertNotEqual(report["rows"][-1]["scope"], report["rows"][-2]["scope"])
        self.assertEqual(len({r["scope"] for r in report["rows"][:7]}), 1)
        self.assertEqual(report["rows"][0]["cap_pct"], 70)
        for r in report["rows"]:
            self.assertEqual((r["hold_cagr"], r["hold_drawdown"], r["control_drawdown"]),
                             ("0.06", "0.2", "0.2"))

    def test_tampering_and_atomic_batches(self):
        packet = self.packet(4)
        packet["result"]["cases"][-1]["policy"]["spec"]["fee_bp"] = 40
        self.save(packet)
        packet = self.packet(3)
        packet["result"]["policy"]["spec"]["top_n"] = 2
        self.save(packet)
        packet = self.packet(2)
        packet["result"]["accounts"]["strategy"]["cagr"] = "NaN"
        self.save(packet)
        packet = self.packet(1)
        self.save(packet)
        (self.folder / (packet["plan_sha256"]+".json")).write_text("{}")
        report = index.library(self.root)
        self.assertEqual(report["rows"], [])
        self.assertEqual(report["skipped"], 5)

    def test_unsafe_files(self):
        packet = self.packet(1)
        key = digest(json_bytes(packet))
        target = self.root / "target"
        record(target,packet)
        path = self.folder / (key+".json")
        path.symlink_to(target)
        self.assertEqual(index.library(self.root)["rows"], [])
        path.unlink()
        self.save(packet)
        with patch.object(index, "_LIMIT", 10):
            self.assertEqual(index.library(self.root)["rows"], [])
        path.chmod(0o644)
        self.assertEqual(index.library(self.root)["rows"], [])
