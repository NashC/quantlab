"""Pi timer entry. Requires installed ownership pins and a signed fresh Mac gate."""
import base64
import json
import os
import stat
import subprocess
import sys
from datetime import datetime
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import pi_scheduler as scheduler


def pinned(path):
    meta = path.lstat()
    if (path.resolve() != path or meta.st_uid != 0 or not stat.S_ISREG(meta.st_mode)
            or meta.st_mode & 0o022):
        raise ValueError("Expected administrator-owned configuration")
    return path.read_bytes()


def attestation(public, envelope):
    signed = json.loads(envelope)
    payload = base64.b64decode(signed["payload"], validate=True)
    signature = base64.b64decode(signed["signature"], validate=True)
    # Pass the signature through a private temporary file. No private key on Pi.
    from tempfile import NamedTemporaryFile
    with NamedTemporaryFile() as tmp:
        tmp.write(signature)
        tmp.flush()
        subprocess.run([scheduler.pi_stage.OPENSSL, "dgst", "-sha256", "-verify", str(public),
                        "-signature", tmp.name], input=payload, check=True, capture_output=True, timeout=10)
    data = json.loads(payload)
    for field in ("collector", "research", "checked"):
        data[field] = datetime.fromisoformat(data[field])
    return data


def run(root, config):
    policy = json.loads(pinned(config))
    public = Path(policy["mac_signer"])
    pinned(public)
    plan = json.loads(pinned(Path(policy["queue"])))
    cert = Path(policy["recipient"])
    if scheduler.digest(cert.read_bytes()) != policy["recipient_sha256"]:
        raise ValueError("Wrong encryption certificate")
    vault = policy["vault"]
    for field in ("password_file", "identity_file"):
        vault[field] = Path(vault[field])
    def gate(epoch):
        payload = Path(policy["gate"]).read_bytes()
        if len(payload) > 8192:
            raise ValueError("Unexpected gate size")
        return attestation(public, payload)
    return scheduler.tick(root, Path(policy["spool"]), cert, plan,
                          gate=gate, vault=vault, restore_bytes=policy["restore_bytes"])


if __name__ == "__main__":
    os.umask(0o077)
    print(run(Path(os.environ["STATE_DIRECTORY"]), Path("/opt/quantlab-collector/pi-runner.json")))
