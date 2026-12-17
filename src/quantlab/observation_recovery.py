"""Recover synthetic P21 documents from a disposable, encrypted local Restic repository."""

import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
from tempfile import TemporaryDirectory

from quantlab import explore_observation
from quantlab.codec import digest, json_bytes
from quantlab.historian import require
from quantlab.observation_report import render
from quantlab.records import record


def drill(folder, key):
    documents = explore_observation.documents(folder, key)
    restic = shutil.which("restic")
    require(restic, "Install Restic for the encrypted rehearsal drill")
    with TemporaryDirectory(prefix="quantlab-rehearsal-") as scratch:
        base = Path(scratch).resolve()
        stage, restored = base / "inputs", base / "restored"
        stage.mkdir(mode=0o700)
        password = base / "password"
        with password.open("x") as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(secrets.token_hex(32))
        for obj in documents:
            record(stage / (digest(json_bytes(obj)) + ".json"), obj)
        names = sorted(p.name for p in stage.iterdir())
        require(len(names) == 3, "Expected three distinct rehearsal records")

        def vault(*args):
            try:
                return subprocess.run(
                    [restic, "--no-cache", "--repo", str(base / "vault"), "--password-file", str(password), *args],
                    cwd=base, env={"HOME": str(base), "TMPDIR": str(base)}, capture_output=True, check=True,
                    timeout=120, text=True,
                ).stdout
            except subprocess.SubprocessError as exc:
                raise ValueError("Disposable encrypted recovery drill failed") from exc

        vault("init")
        log = vault("backup", "--json", "inputs")
        snapshot = json.loads(log.splitlines()[-1])["snapshot_id"]
        shutil.rmtree(stage)
        vault("restore", snapshot, "--verify", "--target", str(restored))
        recovered = restored / "inputs"
        require(sorted(p.name for p in recovered.iterdir()) == names, "Unexpected restored rehearsal files")
        replayed = explore_observation.replay(recovered, key)
        report = digest(render(replayed).encode())
        require(report == digest(render(documents[0]).encode()), "Recovered dashboard changed")
        return dict(state="SYNTHETIC_RESTORE_VERIFIED", snapshot=snapshot, retained_backup=False,
                    documents=names, result_sha256=key, report_sha256=report, rule=replayed["rule"],
                    research_authorized=False, prospective_approved=False, trading_enabled=False)
