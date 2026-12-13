import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

from quantlab import historian_resume as r
from quantlab import historian as h


class ResumeTests(unittest.TestCase):
    def setUp(self):
        self.directory=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.start=datetime(2026,12,14,tzinfo=UTC)
        self.end=self.start+timedelta(hours=3,minutes=28)
        self.now=self.enterContext(patch.object(h,"now",return_value=self.start+timedelta(minutes=8)))
        self.enterContext(patch.object(h,"space"))
        self.backup=self.enterContext(patch.object(h,"_backup_status",return_value={
            "research":{"checked":self.start.isoformat()},"collector":{"checked":self.start.isoformat()}}))
        self.db=h.connection(self.directory/"world.sqlite",create=True)
        self.addCleanup(self.db.close)
        self.n=0
        self.progress=dict(requested=0,directories=0,histories=0,pilot_verified=False,deferred={})
        for job,rows in (("exchanges",[dict(Code=k) for k in ("US","MONEY","TO")]),
                         ("active US",[dict(Code=k,Type="ETF") for k in ("AAA","BBB")])):
            h.save(self.db,job,*self.frame(job,rows))
        self.pi=Mock()
        self.pi.exchange.side_effect=self.reply

    def frame(self,job,rows):
        self.n+=1
        stamp=(self.start+timedelta(seconds=self.n)).isoformat()
        raw=json.dumps(rows).encode()
        return dict(status="ok",reserved=stamp,received=stamp,available_before=8,
                    job=job,length=len(raw),sha256=h.digest(raw)),raw

    def reply(self,job,invalid=False):
        if isinstance(job,str):
            if job=="active TO":
                return dict(status="http",code=403),b""
            return self.frame(job,[])
        output=b""
        slot=(self.start+timedelta(seconds=self.n+1)).isoformat()
        for name in job:
            rows=[]
            if name.startswith("eod") and not invalid:
                rows=[dict(date="2026-12-11",open=1,high=2,low=1,close=2,adjusted_close=2,volume=1)]
            meta,raw=self.frame(name,rows)
            output+=json.dumps(dict(meta,slot=slot)).encode()+b"\n"+raw
        return dict(status="group",count=len(job)),output

    def download(self):
        return r.download(self.db,self.pi,self.start,self.end,self.progress,lambda _:None)

    def test_resume_existing_vintage_and_keep_directory_gaps(self):
        self.assertEqual(self.download(),"eligible_queue_finished")
        self.assertEqual(self.progress["histories"],6)
        self.assertTrue(self.progress["pilot_verified"])
        self.assertEqual(self.progress["deferred"],{"active TO":403})
        self.assertEqual(self.progress["directories"],4)
        self.assertEqual(h.summary(self.db)["catalogue_pending"],3)
        h.verify(self.db)
        self.pi.exchange.reset_mock()
        self.download()
        self.pi.exchange.assert_not_called()

    def test_pilot_blocks_empty_history(self):
        self.pi.exchange.side_effect=lambda job:self.reply(job,invalid=True)
        with self.assertRaisesRegex(ValueError,"requires review"):
            self.download()
        self.assertEqual(self.progress["histories"],3)
        self.assertFalse(self.progress["pilot_verified"])

    def test_pause_quota_and_stale_backup(self):
        self.now.return_value=self.start+timedelta(minutes=28)
        self.assertEqual(self.download(),"backup_break")
        self.now.return_value=self.start+timedelta(minutes=42)
        with self.assertRaisesRegex(ValueError,"backup"):
            self.download()
        self.now.return_value=self.end
        self.assertEqual(self.download(),"window_closed")
        self.pi.exchange.assert_not_called()
        self.now.return_value=self.start
        self.pi.exchange.side_effect=None
        self.pi.exchange.return_value=(dict(status="budget"),b"")
        self.assertEqual(self.download(),"quota_stop")
        self.assertEqual(self.pi.exchange.call_count,1)
