from threading import Event
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from quantlab import studio_jobs, studio_sweep


class Jobs(TestCase):
    def setUp(self):
        self.job = studio_jobs.SweepJob()
        from pathlib import Path
        self.studio = SimpleNamespace(root=Path("unused"))
        saved = dict(policy=dict(spec={}), axes={}, variants=[{},{}])
        for name, value in [("_folder",None),("_get",saved),("expand",saved["variants"])]:
            self.enterContext(patch.object(studio_sweep,name,return_value=value))
        self.start = dict(action="job-start",grid="a"*64)

    def status(self):
        return self.job.call(self.studio,dict(action="job-status"))

    def test_pause_and_resume(self):
        entered, release = Event(), Event()
        def step(studio, request):
            entered.set()
            self.assertTrue(release.wait(5))
            i = request["index"]
            return dict(index=i,total=2,state="FAILED" if i else "COMPLETE")
        with patch.object(studio_sweep,"browser",side_effect=step):
            self.assertEqual(self.status()["state"],"IDLE")
            self.job.call(self.studio,self.start)
            self.assertTrue(entered.wait(5))
            try:
                for req in [self.start, dict(action="job-pause",grid="b"*64,run=self.status()["run"]),
                            dict(self.start,action="job-pause",run="stale")]:
                    with self.assertRaises(ValueError):
                        self.job.call(self.studio, req)
                self.job.call(self.studio,dict(self.start, action="job-pause",run=self.status()["run"]))
                self.assertEqual(self.status()["state"],"PAUSING")
            finally:
                release.set()
            self.job.worker.join(5)
            self.assertEqual(self.status()["state"],"PAUSED")
            self.assertEqual(self.status()["reviewed"],1)
            self.job.call(self.studio,self.start)
            self.job.worker.join(5)
            self.assertEqual(self.status(),dict(run=self.status()["run"],grid="a"*64,state="FINISHED",reviewed=2,total=2,failed=1))

    def test_stop_on_bad_receipt_and_hide_paths(self):
        with patch.object(studio_sweep,"browser",side_effect=ValueError("private /path")):
            self.job.call(self.studio,self.start)
            self.job.worker.join(5)
        self.assertEqual(self.status()["state"],"STOPPED")
        self.assertNotIn("/path", self.status()["message"])
        self.assertEqual(self.status()["reviewed"],0)
