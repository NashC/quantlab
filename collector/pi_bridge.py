"""Serve sealed objects and receive signed freshness proofs through a private local socket."""
import json
import os
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import pi_runner
import pi_stage


def serve(config, request):
    spool = Path(config["spool"])
    if request == {"action": "list"}:
        return json.dumps(pi_stage.listing(spool)).encode()
    if request["action"] == "send":
        name = request["name"]
        if not pi_stage.NAME.fullmatch(name):
            raise ValueError("Invalid filename")
        return pi_stage.send(spool / name)
    if request["action"] != "gate":
        raise ValueError("Unknown bridge action")
    envelope = json.dumps(request["gate"]).encode()
    public = Path(config["mac_signer"])
    pi_runner.pinned(public)
    pi_runner.attestation(public, envelope)
    target = Path(config["gate"])
    with NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
        tmp.write(envelope)
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name, target)
    return b"accepted"


if __name__ == "__main__":
    os.umask(0o077)
    config = json.loads(pi_runner.pinned(Path("/opt/quantlab-collector/pi-runner.json")))
    line = sys.stdin.buffer.readline(8193)
    if len(line) > 8192 or not line.endswith(b"\n"):
        raise ValueError("Invalid bridge frame")
    sys.stdout.buffer.write(serve(config, json.loads(line)))
