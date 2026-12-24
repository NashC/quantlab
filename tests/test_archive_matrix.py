from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from types import SimpleNamespace

import numpy as np

from quantlab import archive_matrix as matrix, archive_qualification


class MatrixTests(TestCase):
    def setUp(self):
        self.enterContext(patch("quantlab.archive_hygiene.audit", side_effect=lambda *_: dict(
            checkpoint=self.source.return_value["checkpoint"], codes=["AAA","BBB","CCC","XXX"], summary={"listings": 4}, findings={})))
        self.enterContext(patch("quantlab.archive_action_review.audit", return_value=dict(
            summary={"checked": 3, "gap_over_1bp": 0}, findings={}, impact_bp=dict.fromkeys(["AAA","BBB","CCC"], 0.0))))
        root = Path(self.enterContext(TemporaryDirectory()))
        version = dict(dirty=False,commit="abc")
        self.app = SimpleNamespace(root=root, startup_provenance=version, source={}, archive_keys=set())
        self.enterContext(patch.object(matrix,"_provenance",return_value=version))
        self.source = self.enterContext(patch.object(matrix,"_identity",
            return_value=dict(checkpoint={"responses":1},pin=None)))
        self.build = self.enterContext(patch.object(archive_qualification,"qualify",side_effect=self.qualify))
        self.window = dict(start_year=2025,end_year=2025)
        self.settings = dict(self.window,top_n=1,frequency="monthly",lookback=63,fee_bp=5)

    def qualify(self, source, days, emit):
        for name in ("AAA","BBB","CCC"):
            rate = .001 if name=="CCC" else 0.
            emit(name,[dict(date=d,dollar_volume=ord(name[0])*1000+i,total_index=str((1+rate)**i),
                            total_return=str(rate) if i else None) for i,d in enumerate(days)])
        return dict(checkpoint=self.source.return_value["checkpoint"],research_authorized=False,
                    instruments=[dict(code=n,state="READY" if n!="XXX" else "BLOCKED",reasons=[] if n!="XXX" else ["missing"])
                                 for n in ("AAA","BBB","CCC","XXX")])

    def call(self,action,**kw):
        return matrix.browser(self.app,dict(action=action,**kw))

    def lab_plan(self):
        settings = dict(self.settings, ranking="momentum", allocation="equal", benchmark="CCC",
                        min_dollar_volume=0,delay=1,sma=0,positive=False,max_volatility=0,
                        max_drawdown=0,cap_pct=100,cash_pct=0)
        return dict(name="Example",symbols=["AAA","BBB","CCC"],settings=settings,
                    matrix=self.call("qualify",**self.window)["matrix"],start="2025-03-12",end="2025-05-15")

    def test_comparison_controls_replay_and_validation(self):
        from quantlab.etf_lab import dispatch
        def varying(source, days, emit):
            def publish(name, rows):
                level = 1.
                for i, row in enumerate(rows):
                    if i:
                        change = float(row["total_return"]) + (.0001 if i%2 else -.0001)
                        level *= 1 + change
                        row.update(total_return=str(change), total_index=str(level))
                emit(name, rows)
            return self.qualify(source, days, publish)
        self.build.side_effect = varying
        plan = self.lab_plan()
        original = dispatch(self.app, dict(action="run", plan=plan))
        plan["risk"] = dict(asset_cap=40, flagged_cap=10, correlation=90)
        saved = dispatch(self.app, dict(action="run", plan=plan))
        self.assertEqual(dispatch(self.app, dict(action="replay", id=saved["id"])), saved)
        c = saved["result"]["comparison"]
        self.assertEqual(len(c["rankings"]), 3)
        self.assertEqual(c["rankings"][0]["original"],original["result"]["accounts"]["strategy"])
        self.assertEqual(c["rankings"][0]["limited"],saved["result"]["accounts"]["strategy"])
        self.assertEqual(len(c["concentration"]),saved["result"]["fills"])
        self.assertAlmostEqual(c["loss"]["drawdown"],saved["result"]["accounts"]["strategy"]["max_drawdown"])
        self.assertGreaterEqual(c["rankings"][0]["mean_cash"],.6-1e-10)
        for invalid in (dict(asset_cap=True),dict(extra=1),dict(correlation=49)):
            with self.assertRaises(ValueError):
                dispatch(self.app,dict(action="run",plan=dict(plan,risk=dict(plan["risk"],**invalid))))

    def test_saved_batch_and_contributions(self):
        from quantlab.etf_lab import dispatch
        plan=self.lab_plan()
        plan["builder"]=dict(entry="none",period=200,exit_drawdown=0,volatility_target=0)
        saved=dispatch(self.app,dict(action="run",plan=plan))
        def fetch(action):
            return dispatch(self.app,dict(action=action,id=saved["id"]))
        report=fetch("attribution")
        self.assertAlmostEqual(report["net"]+10000,saved["result"]["accounts"]["strategy"]["ending_wealth"])
        self.assertAlmostEqual(report["relative"]["net_gap"],saved["result"]["accounts"]["strategy"]["ending_wealth"]
                               -saved["result"]["accounts"]["benchmark"]["ending_wealth"])
        batch=fetch("batch")
        self.assertTrue(batch["summary"]["complete"])
        rows=batch["rows"]
        self.assertEqual(rows,fetch("batch")["rows"])
        self.assertEqual(len({r["id"] for r in rows}),6)
        for r in rows:
            self.assertEqual(dispatch(self.app,dict(action="replay",id=r["id"]))["result"]["accounts"]["strategy"],r["account"])
        with self.assertRaises(ValueError):
            dispatch(self.app,dict(action="run",plan=dict(plan,trial={})))

    def test_lab_exact_window_and_replay(self):
        from quantlab.etf_lab import dispatch
        plan=self.lab_plan()
        data=dispatch(self.app,dict(action="run",plan=plan))
        result=data["result"]
        self.assertEqual([r["code"] for r in data["catalog"]["funds"]],plan["symbols"])
        self.assertEqual((result["days"][0],result["days"][-1]),(plan["start"],plan["end"]))
        self.assertEqual(result["rebalances"][0]["decision"],"2025-03-11")
        self.assertEqual(result["rebalances"][0]["fill"],plan["start"])
        expected=10000/(1+.0005)*1.001**(len(result["days"])-1)
        for key in ("strategy","benchmark"):
            self.assertAlmostEqual(result["accounts"][key]["ending_wealth"],expected,places=7)
        self.assertEqual(dispatch(self.app,dict(action="list"))["items"][0]["id"],data["id"])
        self.app.archive_keys.clear()
        replay=dispatch(self.app,dict(action="replay",id=data["id"]))
        self.assertFalse(replay["can_run"])
        self.assertEqual(result,replay["result"])
        with self.assertRaises(ValueError):
            dispatch(self.app,dict(action="run",plan=plan))
        (self.app.root/"etf-experiments"/(data["id"]+".json")).write_text("{}")
        with self.assertRaisesRegex(ValueError,"checksum"):
            dispatch(self.app,dict(action="replay",id=data["id"]))

    def test_frozen_lab_verifies_cross_revision_inputs_and_never_opens_live(self):
        from quantlab import etf_lab
        plan=self.lab_plan()
        self.app.archive_keys.clear()
        key=plan["matrix"]
        folder=self.app.root/"archive-matrices"
        packet=matrix._get(folder,key)
        newer=dict(commit="new",dirty=False)
        self.app.startup_provenance=newer
        with patch.object(etf_lab,"FROZEN",key), patch.object(matrix,"_provenance",return_value=newer), \
             patch.object(matrix,"_snapshot",side_effect=AssertionError("Live archive touched")):
            def call(action,**kw):
                return etf_lab.dispatch(self.app,dict(action=action,**kw))
            with self.assertRaises(ValueError):
                call("run",plan=plan)
            with self.assertRaises(ValueError):
                call("frozen",matrix=key)
            self.assertTrue(call("frozen")["frozen"])
            self.assertFalse(self.app.archive_keys)
            for bad in (dict(symbols=["AAA","XXX"]),dict(matrix="a"*64),dict(settings=plan["settings"]|dict(end_year=2024))):
                with self.assertRaises(ValueError):
                    call("run",plan=plan|bad)
            saved=call("run",plan=plan)
            original=matrix._get(self.app.root/"etf-experiments",saved["id"])
            self.assertEqual(original["creator"],newer)
            self.assertEqual(original["qualification_commit"],"abc")
            self.app.etf_frozen=None
            self.assertEqual(call("replay",id=saved["id"]),saved)
            blob=folder/(packet["blob"]+".bin")
            raw=blob.read_bytes()
            blob.write_bytes(bytes([raw[0]^1])+raw[1:])
            for action,kw in (("frozen",{}),("run",dict(plan=plan)),("replay",dict(id=saved["id"]))):
                with self.assertRaisesRegex(ValueError,"Changed return cache"):
                    call(action,**kw)

    def test_lab_eligibility_and_execution_delay(self):
        from quantlab.etf_lab import dispatch
        plan=self.lab_plan()
        for change in (dict(symbols=["AAA","XXX"]),dict(start="2025-03-15"),
                       dict(end="2025-03-12"),dict(start="2024-12-30"),
                       dict(settings=plan["settings"]|dict(benchmark="XXX")),
                       dict(settings=plan["settings"]|dict(fee_bp=-1))):
            with self.assertRaises(ValueError):
                dispatch(self.app,dict(action="run",plan=plan|change))
        plan["settings"]["delay"]=5
        plan.update(start="2025-03-31",end="2025-05-01")
        result=dispatch(self.app,dict(action="run",plan=plan))["result"]
        self.assertEqual(result["fills"],1)
        self.assertEqual(result["rebalances"][0]["fill"],"2025-04-04")
        self.assertEqual(result["wealth"]["benchmark"][:4],[10000.]*4)

    def test_aligned_volume_and_legacy_columns(self):
        import hashlib
        folder=self.app.root/"archive-matrices"
        key=self.call("qualify",**self.window)["matrix"]
        codes=["AAA","BBB","CCC"]
        packet, values, volume=matrix._load(folder,key,codes,with_volume=True)
        np.testing.assert_array_equal(volume[0],[65001,66001,67001])
        np.testing.assert_array_equal(volume[-1],volume[0]+len(values)-1)
        raw=values.astype("<f8").tobytes(order="F")
        blob=hashlib.sha256(raw).hexdigest()
        path=folder/(blob+".bin")
        path.write_bytes(raw)
        path.chmod(0o600)
        legacy=matrix._put(folder,dict(packet,schema=1,blob=blob))
        _, old, missing=matrix._load(folder,legacy,codes,with_volume=True)
        np.testing.assert_array_equal(values,old)
        self.assertIsNone(missing)
        for invalid in (0,None,"nan","inf"):
            rows=[dict(date="a",total_index="1",total_return=None),
                  dict(date="b",total_index="1",total_return="0",dollar_volume=invalid)]
            with self.assertRaisesRegex(ValueError,"dollar volume"):
                matrix._column(rows,["a","b"])

    def test_bound_publication(self):
        from quantlab import archive_publication as pub
        with patch.object(pub.archive_hygiene, "audit", return_value=dict(checkpoint={})):
            with self.assertRaisesRegex(ValueError, "calendar audit"):
                self.call("qualify", **self.window)
        with patch.object(pub.archive_hygiene, "audit", return_value=dict(
                checkpoint=self.source.return_value["checkpoint"], codes=["AAA","BBB","CCC","ZZZ"],
                summary={"listings":4}, findings={})):
            with self.assertRaisesRegex(ValueError, "calendar audit"):
                self.call("qualify", **self.window)
        with patch.object(pub.archive_action_review, "audit", return_value=dict(
                summary={"checked":3}, findings={}, impact_bp={"AAA":0})):
            with self.assertRaisesRegex(ValueError, "action audit"):
                self.call("qualify", **self.window)
        self.assertFalse(list(self.app.root.rglob("*.index")))
        first = self.call("qualify", **self.window)
        self.assertEqual(first["publication"]["grades"], {"C":3,"D":1})
        self.assertFalse(first["publication"]["research_authorized"])
        self.assertGreater(first["panel_bytes"], 0)
        self.assertIsNone(first["instruments"][-1]["impact_bp"])
        self.assertEqual(pub.grade(dict(state="BLOCKED", reasons=["Missing listing ISIN"])), "F")
        folder = self.app.root/"archive-matrices"
        packet = matrix._get(folder, first["matrix"])
        packet["instruments"][0]["grade"] = "A"
        with self.assertRaisesRegex(ValueError, "eligibility evidence"):
            matrix._load(folder, matrix._put(folder, packet))
        packet["instruments"][0]["grade"] = "C"
        packet["publication"]["actions"]["gap_over_1bp"] = 2
        with self.assertRaisesRegex(ValueError, "publication totals"):
            matrix._load(folder, matrix._put(folder, packet))
        with patch.object(pub, "POLICY", "next"):
            new = self.call("qualify", **self.window)
            self.assertNotEqual(new["matrix"], first["matrix"])
            self.assertEqual(new["publication"]["policy"], "next")

    def test_reuse_subset_and_replay(self):
        original=self.call("qualify",**self.window)
        self.assertFalse(original["cached"])
        self.assertEqual(original["review"]["eligible"], 3)
        self.assertEqual(original["review"]["groups"][0]["sample"][0]["code"], "XXX")
        self.assertTrue(self.call("qualify",**self.window)["cached"])
        self.build.assert_called_once()
        key=original["matrix"]
        packet, values=matrix._load(self.app.root/"archive-matrices",key,["BBB","CCC"])
        self.assertEqual(values.shape,(len(packet["days"])-1,2))
        self.assertTrue(np.all(values[:,0]==0) and np.all(values[:,1]==.001))
        result=self.call("run",matrix=key,symbols=["BBB","CCC"],settings=self.settings)
        self.assertGreater(result["accounts"]["strategy"]["ending_wealth"],10000)
        self.app.archive_keys.clear()
        with self.assertRaises(ValueError):
            self.call("run",matrix=key,symbols=["BBB","CCC"],settings=self.settings)
        self.source.side_effect=ValueError("Offline")
        self.assertEqual(result,self.call("replay",sha256=result["sha256"]))
        with self.assertRaisesRegex(ValueError,"Offline"):
            self.call("qualify",**self.window)

    def test_reject_mixed_window_symbols_and_tampering(self):
        key=self.call("qualify",**self.window)["matrix"]
        for symbols in (["BBB","AAA"],["AAA","AAA"],["AAA","XXX"],None):
            with self.assertRaises(ValueError):
                self.call("run",matrix=key,symbols=symbols,settings=self.settings)
        with self.assertRaisesRegex(ValueError,"original revision"):
            self.call("run",matrix=key,symbols=["BBB","CCC"],settings=dict(self.settings,start_year=2024))
        blob=next(self.app.root.rglob("*.bin"))
        raw=blob.read_bytes()
        blob.write_bytes(bytes([raw[0]^1])+raw[1:])
        with self.assertRaisesRegex(ValueError,"Changed return"):
            self.call("qualify",**self.window)
        with self.assertRaisesRegex(ValueError,"Changed return"):
            self.call("run",matrix=key,symbols=["BBB","CCC"],settings=self.settings)

    def test_external_benchmark_and_builder_receipt(self):
        key = self.call("qualify",**self.window)["matrix"]
        settings = dict(self.settings,benchmark="CCC",delay=2,allocation="equal",cap_pct=25,
                        cash_pct=10,max_drawdown=0,max_volatility=0,sma=0,positive=False,
                        ranking="momentum",min_dollar_volume=0)
        plan = dict(matrix=key,symbols=["AAA","BBB"],settings=settings)
        result = self.call("run",**plan)
        self.assertEqual(result["universe_size"],2)
        self.assertEqual(result["wealth"]["benchmark"][0],10000)
        self.assertAlmostEqual(result["wealth"]["benchmark"][-1],
                               10000/1.0005*1.001**(len(result["days"])-2))
        self.assertEqual(self.call("replay",sha256=result["sha256"]),result)
        self.assertEqual(result["rebalances"][0]["counts"],
                         dict(liquid=2,passing=2,selected=1,invested=1))
        folder=self.app.root/"archive-runs"
        legacy=matrix._get(folder,result["sha256"])
        self.assertEqual(legacy["schema"],2)
        legacy["schema"]=1
        for fill in legacy["result"]["rebalances"]:
            fill.pop("counts")
        old_key=matrix._put(folder,legacy)
        replay=self.call("replay",sha256=old_key)
        self.assertNotIn("counts",replay["rebalances"][0])
        self.assertEqual(replay["accounts"],result["accounts"])
        settings["benchmark"]="XXX"
        with self.assertRaisesRegex(ValueError,"Benchmark"):
            self.call("run",**plan)

    def test_named_selection_survives_restart_and_rejects_blocked(self):
        matrix_id = self.call("qualify",**self.window)["matrix"]
        def call(action, **fields):
            return matrix.dispatch(self.app,dict(action=action,**fields))
        req = dict(matrix=matrix_id,name="Core",symbols=["AAA","BBB"])
        saved = call("save_universe",**req)
        self.assertEqual(saved,call("save_universe",**req))
        other = call("save_universe",**dict(req,symbols=["BBB","CCC"]))
        self.assertNotEqual(saved,other)
        with self.assertRaises(ValueError):
            call("save_universe",**dict(req,symbols=["BBB","XXX"]))
        self.app.archive_keys.clear()
        self.assertEqual(len(call("universes")["items"]),2)
        (self.app.root/"archive-universes"/(other["key"]+".json")).write_bytes(b"broken")
        remaining=call("universes")
        self.assertEqual(remaining["unavailable"],1)
        self.assertEqual([v["key"] for v in remaining["items"]],[saved["key"]])
        with self.assertRaises(ValueError):
            call("open_universe",**other)
        self.assertEqual(call("open_universe",**saved)["symbols"],req["symbols"])
        with self.assertRaises(ValueError):
            call("save_universe",**req)

    def test_poll_single_active_window(self):
        from threading import Event
        release = Event()
        self.app.archive_job = None
        req = dict(action="qualify",**self.window)
        def wait_then_emit(*args):
            self.assertTrue(release.wait(5))
            return self.qualify(*args)
        self.build.side_effect=wait_then_emit
        try:
            job = matrix.dispatch(self.app,req)
            self.assertEqual(job["state"],"CHECKING")
            self.assertEqual(matrix.dispatch(self.app,req),job)
            with self.assertRaises(ValueError):
                matrix.dispatch(self.app,dict(req,start_year=2021))
            with self.assertRaises(ValueError):
                matrix.dispatch(self.app,dict(action="status",job="unknown"))
        finally:
            release.set()
        self.app.archive_job[2].result(timeout=10)
        ready = matrix.dispatch(self.app,dict(action="status",job=job["job"]))
        self.assertEqual(ready["state"],"READY")

    def test_cross_revision_replay_requires_identical_receipt(self):
        key=self.call("qualify",**self.window)["matrix"]
        saved=self.call("run",matrix=key,symbols=["AAA","CCC"],settings=self.settings)
        self.app.startup_provenance=dict(dirty=False,commit="def")
        with patch.object(matrix,"_provenance",return_value=self.app.startup_provenance):
            replay=self.call("replay",sha256=saved["sha256"])
            self.assertEqual(replay["original_commit"],"abc")
            self.assertEqual(replay["verified_commit"],"def")
            with patch("quantlab.archive_engine.run",return_value={}):
                with self.assertRaisesRegex(ValueError,"Different archived result"):
                    self.call("replay",sha256=saved["sha256"])
            with self.assertRaisesRegex(ValueError,"original revision"):
                self.call("run",matrix=key,symbols=["AAA","CCC"],settings=self.settings)

    def test_checkpoint_change_and_incomplete_publication(self):
        key=self.call("qualify",**self.window)["matrix"]
        self.source.return_value["checkpoint"]={"responses":2}
        self.assertNotEqual(self.call("qualify",**self.window)["matrix"],key)
        self.source.return_value["checkpoint"]={"responses":3}
        self.build.side_effect=ValueError("interrupted")
        with self.assertRaisesRegex(ValueError,"interrupted"):
            self.call("qualify",**self.window)
        self.assertEqual(len(list(self.app.root.rglob("*.index"))),2)

    def test_reject_nonfinite_and_wrong_index(self):
        for r in ("NaN","-1",".01"):
            with self.assertRaises(ValueError):
                matrix._column([dict(date="a",total_index="1",total_return=None),
                                dict(date="b",total_index="1",total_return=r)],["a","b"])

    def test_expanded_window_is_separate_and_replays(self):
        from quantlab import etf_lab as lab
        plan = self.lab_plan()
        self.app.archive_keys.clear()
        key = plan["matrix"]
        with patch.object(lab, "EXPANDED", key):
            def call(action, **kw):
                return lab.dispatch(self.app, dict(action=action, **kw))
            with self.assertRaises(ValueError):
                call("expanded", matrix=key)
            with self.assertRaises(ValueError):
                call("inspect", matrix=key)
            self.assertEqual(call("expanded")["matrix"],key)
            with self.assertRaises(ValueError):
                call("inspect", matrix=key, symbols=["XXX"], start=plan["start"], end=plan["end"])
            saved = call("run",plan=plan)
            self.app.etf_frozen = lab.FROZEN
            with self.assertRaises(ValueError):
                call("run",plan=plan)
            self.assertEqual(call("replay",id=saved["id"]),saved)

    def test_horizon_actions_require_reviewed_matrix(self):
        from quantlab import etf_lab as lab
        plan = self.lab_plan()
        self.app.archive_keys.clear()
        for action, attribute in (("one_year", "ONE_YEAR"), ("ten_year", "TEN_YEAR")):
            with self.subTest(action=action), patch.object(lab,attribute,plan["matrix"]):
                with self.assertRaises(ValueError):
                    lab.dispatch(self.app,dict(action=action,matrix=plan["matrix"]))
                panel = lab.dispatch(self.app,dict(action=action))
                self.assertTrue(panel["frozen"])
                result = lab.dispatch(self.app,dict(action="run",plan=plan))
                self.assertEqual(result,lab.dispatch(self.app,dict(action="replay",id=result["id"])))

    def test_blend_endpoints_and_independent_comparison(self):
        from quantlab.etf_lab import dispatch
        plan = self.lab_plan()
        def run(pct):
            mix = dict(weights={"AAA":60,"BBB":40},method="fixed",tactical_pct=pct)
            return dispatch(self.app,dict(action="run",plan=dict(plan,portfolio=mix)))
        zero, half, full = run(0),run(50),run(100)
        first = half["result"]["rebalances"][0]
        self.assertEqual({p["symbol"]:p["weight"] for p in first["positions"]},
                         dict(AAA=.3,BBB=.2,CCC=.5))
        self.assertEqual(first["counts"]["invested"],3)
        self.assertAlmostEqual(first["fee"],10000*.0005/1.0005)
        self.assertEqual(zero["result"]["accounts"]["strategy"],half["result"]["portfolio"]["core"])
        self.assertEqual(full["result"]["accounts"]["strategy"],half["result"]["portfolio"]["tactical"])
        ids = [x["id"] for x in (half,zero,full)]
        diff = dispatch(self.app,dict(action="compare_saved",ids=ids))
        self.assertTrue(diff["matched"])
        self.assertEqual([r["id"] for r in diff["rows"]],ids)
        quarterly = dispatch(self.app,dict(action="run",plan=dict(plan,settings=dict(plan["settings"],frequency="quarterly"))))
        mismatch = dispatch(self.app,dict(action="compare_saved",ids=[ids[0],quarterly["id"]]))
        self.assertFalse(mismatch["matched"])
        self.assertEqual(mismatch["differences"],["frequency"])
        with self.assertRaises(ValueError):
            dispatch(self.app,dict(action="compare_saved",ids=ids[:1]*2))
        (self.app.root/"etf-experiments"/(ids[1]+".json")).write_text("{}")
        with self.assertRaisesRegex(ValueError,"checksum"):
            dispatch(self.app,dict(action="compare_saved",ids=ids))
