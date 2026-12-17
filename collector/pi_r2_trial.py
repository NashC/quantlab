"""One manual synthetic R2 round trip. Never invoked by the acquisition timer."""
import argparse
import getpass
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import warnings
from pathlib import Path

import pi_vault as vault


PREFIX = b"QuantLab synthetic R2 trial\n"


def recover(run, pin, snapshot, expected):
    """An independent client can use a bucket-scoped read-only credential."""
    vault.require(vault.HEX.fullmatch(snapshot) and vault.HEX.fullmatch(expected), "Invalid trial receipt")
    name = f"{expected}.{expected}.cms"

    def reader(*args):
        return run("--no-lock", *args)

    vault._pin(pin, reader)
    data = reader("dump", snapshot, "/" + name)
    vault.require(len(data) == len(PREFIX)+1024 and data.startswith(PREFIX)
                  and hashlib.sha256(data).hexdigest() == expected, "Recovered trial differs")
    return dict(repository_id=pin, snapshot=snapshot, sha256=expected, bytes=len(data),
                filename=name, restored=True, rehearsal=True, verified=False)


def trial(account, keys, password, *, initialize=False, pin=None, restore=None):
    vault.require(bool(initialize) != bool(pin), "Choose initialization or a pinned repository")
    vault.require(restore is None or (pin and len(restore) == 2), "Restore needs an existing repository")
    vault.require(re.fullmatch("[a-f0-9]{32}", account), "Invalid account")
    vault.require(isinstance(keys, (list, tuple)) and len(keys) == 2 and keys[0] != keys[1]
                  and all(re.fullmatch("[A-Za-z0-9+/=_-]{16,128}", k) for k in keys),
                  "Invalid credentials")
    vault.require(len(password) >= 24 and password == password.strip() and password not in keys
                  and not any(c in password for c in "\r\n\0"),
                  "Use a dedicated saved repository password")
    binary = shutil.which("restic")
    vault.require(binary, "Install restic first")
    repo = f"s3:https://{account}.r2.cloudflarestorage.com/quantlab-pi-pilot/v1"
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        key = root / "password"
        with key.open("x") as stream:
            key.chmod(0o600)
            stream.write(password)
        run = vault._client(binary, repo, key,
                            ["-o", "s3.region=auto", "-o", "s3.bucket-lookup=path",
                             "-o", "s3.storage-class=STANDARD"], s3_keys=keys)
        if restore is not None:
            return recover(run, pin, *restore)
        if initialize:
            run("init")
            pin = json.loads(run("cat", "config"))["id"]
            vault.require(vault.HEX.fullmatch(pin), "Missing repository ID")
            print("Save the repository ID for subsequent checks", pin, flush=True)
        spool = root / "spool"
        spool.mkdir(mode=0o700)
        payload = PREFIX + os.urandom(1024)
        digest = hashlib.sha256(payload).hexdigest()
        sample = spool / f"{digest}.{digest}.cms"
        sample.write_bytes(payload)
        sample.chmod(0o600)
        result = vault._roundtrip(sample, digest, pin, run)
        return dict(result, rehearsal=True, verified=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--initialize", action="store_true")
    mode.add_argument("--repository-id")
    parser.add_argument("--restore", nargs=2, metavar=("SNAPSHOT", "SHA256"),
                        help="Read back a prior trial without writing a snapshot")
    args = parser.parse_args()
    if args.restore and not args.repository_id:
        parser.error("Restore requires --repository-id")
    if not sys.stdin.isatty():
        parser.error("Use a private interactive terminal")
    # Abort before getpass can fall back to echoing secrets.
    warnings.simplefilter("error", getpass.GetPassWarning)
    os.umask(0o077)
    account = input("Cloudflare account ID: ").strip()
    keys = (getpass.getpass("Pilot access key ID: "), getpass.getpass("Pilot secret access key: "))
    password = getpass.getpass("Saved restic password (24+ characters): ")
    if args.initialize and password != getpass.getpass("Confirm restic password: "):
        parser.error("Passwords differ")
    try:
        print(json.dumps(trial(account, keys, password, initialize=args.initialize, pin=args.repository_id,
                               restore=args.restore)))
    except Exception:
        sys.exit("R2 trial failed. Check bucket, credentials, repository ID and restic. No acquisition approval.")
