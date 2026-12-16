"""Build a quiet verified pilot queue or sync a sealed inbox and renew readiness."""
import argparse
import base64
import fcntl
import json
import subprocess
import plistlib
import re
from itertools import islice
from pathlib import Path

import pi_stage
from quantlab import historian as h, historian_daily as daily, historian_resume as resume


def sync_agent(python, script, epoch, inbox, key, signer):
    """Render only. Loading requires separate deployment of the private runtime."""
    h.require(re.fullmatch("[0-9a-f]{64}", epoch) and key != signer, "Invalid sync identity")
    h.require(all(p.is_absolute() for p in (python, script, inbox, key, signer)), "Use absolute paths")
    return plistlib.dumps(dict(Label="local.quantlab.pi-inbox", RunAtLoad=True, StartInterval=120,
                               ProcessType="Background", Umask=0o077,
                               ProgramArguments=[str(python), "-B", str(script), epoch,
                                                 str(inbox), str(key), str(signer)]))


def queue(prefix, count=300):
    h.require(type(count) is int and 2 <= count <= daily.LIMIT, "Invalid pilot size")
    with (resume.BASE / "daily.lock").open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        resume.ensure_ready(h.now())
        progress = daily.initial(h.now().date())
        latest = max(resume.BASE.glob("????-??-??.json"))
        checkpoint = json.loads(latest.read_bytes())
        h.require(checkpoint["vintage"] == str(daily.VINTAGE) and not checkpoint.get("in_flight")
                  and checkpoint["state"] in {"paused", "run_limit", "quota_stop"},
                  "Unsettled acquisition checkpoint")
        progress["deferred"].update(checkpoint["deferred"])
        with resume.archive(h.ROOT/f"{daily.VINTAGE}.sqlite", False) as db:
            h.require(h.verify(db) == prefix, "Queue base differs from verified backup")
            jobs = list(islice(daily.pending(db, progress), count))
            h.require(len(jobs) == count and all(j.split()[0] in h.KINDS for j in jobs),
                      "Expected a bounded history-only queue")
    return dict(vintage=str(daily.VINTAGE), prefix=prefix["responses"],
                prefix_sha256=prefix["sha256"], jobs=jobs)


def sign(epoch, key):
    pi_stage.private(key)
    clock = h.now()
    resume.ensure_ready(clock)
    verified = h._backup_status(h.HOME, clock)
    payload = json.dumps(dict(epoch=epoch, ready=True, checked=clock.isoformat(),
                              collector=verified["collector"]["checked"],
                              research=verified["research"]["checked"]), sort_keys=True).encode()
    signature = subprocess.run([pi_stage.OPENSSL, "dgst", "-sha256", "-sign", str(key)],
                               input=payload, capture_output=True, timeout=10, check=True).stdout
    return dict(payload=base64.b64encode(payload).decode(), signature=base64.b64encode(signature).decode())


def exchange(request):
    command = [*pi_stage.SSH[:-3], "/usr/bin/nc", "-N", "-w", "120", "-U", "/run/quantlab-pi-bridge.sock"]
    return subprocess.run(command, input=json.dumps(request).encode()+b"\n",
                          check=True, timeout=180, stdout=subprocess.PIPE).stdout


def sync(epoch, inbox, key, signer):
    h.require(not signer.samefile(key), "Use independent signing and decryption keys")
    def fetch(action, name):
        return exchange(dict(action=action, name=Path(name).name) if action == "send" else dict(action=action))
    result = pi_stage.pull_inventory(fetch, "/", inbox, key, h.capacity(h.HOME)["restore_bytes"])
    h.require(exchange(dict(action="gate", gate=sign(epoch, signer))) == b"accepted", "Gate rejected")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("epoch")
    for arg in ("inbox", "key", "signer"):
        parser.add_argument(arg, type=Path)
    print(json.dumps(sync(**vars(parser.parse_args()))))
