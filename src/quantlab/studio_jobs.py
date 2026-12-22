"""One local frozen sweep at a time. Durable progress lives in verified trial receipts."""
from threading import Lock, Thread
from uuid import uuid4

from quantlab import studio_sweep
from quantlab.historian import require


class SweepJob:
    def __init__(self):
        self.lock = Lock()
        self.status = dict(state="IDLE")
        self.worker = None

    def call(self, studio, request):
        action = request["action"]
        with self.lock:
            if action == "job-status":
                require(set(request) == {"action"}, "Status takes no arguments")
                return self.status.copy()
            require(set(request) == ({"action", "grid", "run"} if action == "job-pause" else {"action", "grid"}), "Expected saved sweep ID")
            grid = request["grid"]
            if action == "job-pause":
                require(self.status.get("grid") == grid and self.status["state"] == "RUNNING"
                        and request["run"] == self.status["run"],
                        "Check the running sweep first")
                self.status["state"] = "PAUSING"
            else:
                require(action == "job-start", "Unknown sweep request")
                require(self.worker is None or not self.worker.is_alive(), "A sweep is active")
                folder = studio_sweep._folder(studio.root / "studio-grids")
                frozen = studio_sweep._get(folder, grid)
                variants = studio_sweep.expand(frozen["policy"]["spec"], frozen["axes"])
                require(studio_sweep.json_bytes(variants) == studio_sweep.json_bytes(frozen["variants"]),
                        "Changed grid")
                self.status = dict(grid=grid, run=uuid4().hex, state="RUNNING", total=len(variants), reviewed=0, failed=0)
                self.worker = Thread(target=self._run, args=(studio, grid, len(variants)), daemon=True)
                self.worker.start()
            return self.status.copy()

    def _run(self, studio, grid, count):
        try:
            for index in range(count):
                with self.lock:
                    if self.status["state"] == "PAUSING":
                        self.status["state"] = "PAUSED"
                        return
                row = studio_sweep.browser(studio, dict(action="step", grid=grid, index=index))
                require(row["total"] == count and row["index"] == index and
                        row["state"] in ("COMPLETE", "FAILED"), "Unexpected trial receipt")
                with self.lock:
                    self.status["reviewed"] += 1
                    self.status["failed"] += int(row["state"] == "FAILED")
            with self.lock:
                self.status["state"] = "FINISHED"
        except Exception as exc:
            # Report a safe message across the loopback boundary, never local paths.
            reason = str(exc) if isinstance(exc, ValueError) else ""
            with self.lock:
                self.status.update(state="STOPPED", message=reason if reason and "/" not in reason
                                   and len(reason)<200 else "Check storage, revision and saved inputs.")
