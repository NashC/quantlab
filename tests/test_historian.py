import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from quantlab import historian as h
from quantlab import historian_daily as daily


class WorldTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = h.connection(self.root/"test.db",create=True)
        self.addCleanup(self.db.close)
        self.i = 0
        self.enterContext(patch.object(h,"space"))
        self.enterContext(patch.object(h,"_backup_status"))

    def remote(self,job):
        self.i+=1
        rows = {"exchanges":[dict(Code="US"),dict(Code="LSE")],
                "active US":[dict(Code="AAA",Type="ETF"),dict(Code="BAD/NAME")],
                "delisted US":[dict(Code="AAA")],"active LSE":[dict(Code="AAA")],
                "eod US AAA":[dict(date="2023-01-01",open=1,low=1,high=2,close=2,adjusted_close=2,volume=12)]}
        data=json.dumps(rows.get(job,[])).encode()
        stamp=f"2025-01-01T00:00:{self.i:02}+00:00"
        return dict(job=job,status="ok",reserved=stamp,received=stamp,available_before=100,sha256=h.digest(data)),data

    def test_resumable_catalogue_and_complete_data(self):
        with patch.object(h,"request",side_effect=self.remote):
            self.assertEqual(h.acquire(self.db,2),2)
            self.assertEqual(h.summary(self.db)["next_job"],"delisted US")
            self.assertEqual(h.acquire(self.db,1),1)
            self.assertEqual(h.summary(self.db)["next_job"],"active INDX")
            self.assertEqual(h.acquire(self.db,20),4)
            self.assertEqual(h.acquire(self.db,20),0)
            r=h.summary(self.db)
            self.assertEqual([r[k] for k in ("unsupported","ambiguous_addresses","remaining_calls_known")],[1,1,6])
            self.assertEqual(h.acquire(self.db,20,True),6)
            self.assertEqual(h.acquire(self.db,20,True),0)
        self.assertEqual(self.i,13)
        h.verify(self.db)
        reader=h.connection(self.root/"test.db")
        self.addCleanup(reader.close)
        self.assertEqual(reader.execute("""SELECT json_extract(provider_json,'$.close'),research_authorized
                FROM history_rows WHERE job='eod US AAA'""").fetchall(),[(2,0)])
        self.assertEqual(h.summary(self.db)["next_job"],None)
        self.assertFalse(h.summary(self.db)["research_authorized"])
        self.db.execute("UPDATE listings SET name='changed'")
        with self.assertRaises(ValueError):
            h.verify(self.db)

    def test_bad_payload_and_changed_hash(self):
        meta,body=self.remote("exchanges")
        with self.assertRaises(ValueError):
            h.save(self.db,"exchanges",meta,body+b" ")
        h.save(self.db,"exchanges",meta,body)
        self.db.execute("UPDATE responses SET sha256='bad'")
        with self.assertRaises(ValueError):
            h.verify(self.db)

    def test_daily_audit_reuses_only_identical_verified_bytes(self):
        with patch.object(h,"request",side_effect=self.remote):
            h.acquire(self.db,10,True)
            prior = h.verify(self.db)
            h.acquire(self.db,4,True)
        updated = h.verify(self.db, prior=prior)
        self.assertEqual(updated, h.verify(self.db))
        self.assertGreater(updated["responses"], prior["responses"])
        for field in ("rows=9", "original_zlib=x'FF'", "state='STORED'", "issues='{}'"):
            self.db.execute(f"UPDATE responses SET {field} WHERE job='div US AAA'")
            with self.assertRaisesRegex(ValueError,"Previously audited"):
                h.verify(self.db,prior=prior)
            self.db.rollback()
        self.db.execute("DELETE FROM responses WHERE job='splits US AAA'")
        with self.assertRaisesRegex(ValueError,"Previously audited"):
            h.verify(self.db,prior=updated)

    def test_stop_before_charge_and_resume_after_failure(self):
        with patch.object(h,"request",side_effect=self.remote), patch.object(h,"space",side_effect=ValueError):
            with self.assertRaises(ValueError):
                h.acquire(self.db,2)
            self.assertEqual(self.i,0)
        with patch.object(h,"request",side_effect=[self.remote("exchanges"),ValueError]):
            with self.assertRaises(ValueError):
                h.acquire(self.db,2)
        self.assertEqual(h.summary(self.db)["next_job"],"active US")

    def test_data_integrity(self):
        self.assertIn("split",h.issues("splits",[dict(date="2025-01-01",split="1/1")]))
        self.assertIn("empty",h.issues("div",[]))
        self.assertIn("invalid_fields",h.issues("eod",[dict(date="2026-01-01")]))
        self.assertIn("cash",h.issues("div",[dict(date="2023-12-12",unadjustedValue=0)]))

    def test_deferred_market_remains_pending(self):
        with patch.object(h,"request",side_effect=self.remote):
            self.assertEqual(h.acquire(self.db,20,defer={"LSE"}),5)
            self.assertEqual(h.summary(self.db)["catalogue_pending"],2)
            self.assertEqual(h.acquire(self.db,20),2)
        h.verify(self.db)

    def test_first_daily_window_prioritizes_a_verified_venue_sample_in_its_own_group(self):
        def directories(job):
            meta, body = self.remote(job)
            if job == "active LSE":
                body = json.dumps([dict(Code="AAA", Exchange="LSE", Isin="US123", Type="ETF")]).encode()
                meta["sha256"] = h.digest(body)
            return meta, body

        with patch.object(h, "request", side_effect=directories):
            h.acquire(self.db, 20)
        progress = dict(pilot_verified=True, deferred={"div LSE AAA": 404}, requested=0, group=300)
        with patch.object(daily, "VENUE_SAMPLE", (("LSE", "AAA", "US123"),)):
            sample = daily.sample_jobs(self.db, daily.FIRST, progress)
            self.assertEqual(sample, ("eod LSE AAA", "splits LSE AAA"))
            self.assertEqual(daily.sample_jobs(self.db, daily.FIRST+timedelta(days=1), progress), ())
            self.assertEqual(daily.sample_jobs(self.db, daily.FIRST, dict(progress, pilot_verified=False)), ())
            with (patch.object(h, "now", return_value=datetime.fromisoformat("2026-12-15T00:10:00+00:00")),
                  patch.object(daily.resume, "ensure_ready"),
                  patch.object(daily, "exchange", return_value=(dict(status="budget"), b"")) as request):
                self.assertEqual(daily.download(self.db, daily.FIRST, progress, lambda _: None), "quota_stop")
            request.assert_called_once_with(dict(day=str(daily.FIRST), jobs=list(sample)))
            self.assertEqual(progress["requested"], len(sample))
            self.assertFalse(next(daily.pending(self.db, progress)).startswith("eod LSE "))

    def test_full_restore_and_floor_reserved(self):
        with patch.object(h.shutil,"disk_usage") as usage:
            home = self.root / ".quantlab"
            home.mkdir()
            (home / "archive").write_bytes(b"abc")
            usage.return_value.free = (51 << 30) + 203
            self.assertEqual(h.capacity(home)["additional_archive_bytes"],100)
            usage.return_value.free = (51 << 30) + 3
            self.assertEqual(h.capacity(home)["additional_archive_bytes"],0)

    def test_partial_group_commits_only_valid_prefix(self):
        with patch.object(h,"request",side_effect=self.remote):
            h.acquire(self.db,20)
        group=list(h.jobs(self.db))[:3]
        def transfer(line):
            self.assertEqual(json.loads(line),group)
            frames=b""
            for job in group[:2]:
                meta,raw=self.remote(job)
                meta.update(length=len(raw),slot="2025-01-01T00:00:07+00:00")
                frames+=json.dumps(meta).encode()+b"\n"+raw
            return dict(status="http",code=403),frames
        with patch.object(h,"transfer",side_effect=transfer):
            with self.assertRaisesRegex(ValueError,"HTTP 403"):
                h.acquire(self.db,3,True,batch_size=3)
        self.assertEqual(next(h.jobs(self.db)),group[2])
        self.assertEqual(next(h.batches(self.db))[2],2)
        h.verify(self.db)
        self.db.execute("UPDATE batches SET completed=3")
        with self.assertRaises(ValueError):
            h.verify(self.db)
