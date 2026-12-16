"""Private append-only encrypted Pi staging and pull-only Mac inbox.

Run send over authenticated, pinned SSH. Pipe it to receive with the filename
obtained from the trusted inventory. Public key encryption protects contents,
not sender identity. Never delete the original on a transfer acknowledgement.
"""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
from tempfile import NamedTemporaryFile

OPENSSL = "/opt/homebrew/bin/openssl" if sys.platform == "darwin" else "/usr/bin/openssl"
GIB = 1 << 30
CAP = GIB
MAX_FRAME = (96 << 20) + 2049
MAX_FILE = MAX_FRAME + 65536
NAME = re.compile(r"([0-9a-f]{64})\.([0-9a-f]{64})\.cms")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def private(path, directory=False, public=False):
    mode = path.lstat()
    require(path.resolve() == path and mode.st_uid == os.getuid()
            and not mode.st_mode & (0o022 if public else 0o077)
            and (stat.S_ISDIR(mode.st_mode) if directory else stat.S_ISREG(mode.st_mode)),
            "Unsafe staging path or permissions")


def inventory(root):
    private(root, directory=True)
    result = {}
    for entry in root.iterdir():
        private(entry)
        match = NAME.fullmatch(entry.name)
        require(match and match[1] not in result and 0 < entry.stat().st_size <= MAX_FILE,
                "Unrecognized, interrupted or duplicate staging file")
        result[match[1]] = entry
    return result


def capacity(root, files, size, restore_bytes):
    used = sum(p.stat().st_size for p in files.values())
    require(type(restore_bytes) is int and restore_bytes >= 0, "Invalid restore requirement")
    require(used + size <= CAP, "Staging cap reached")
    require(shutil.disk_usage(root).free > 51*GIB + restore_bytes + used + 2*size,
            "Staging floor, restore or margin unavailable")


def preflight(root, restore_bytes=0):
    """Reserve worst-case room before dispatch under the caller's single writer lock."""
    capacity(root, inventory(root), MAX_FILE, restore_bytes)


def cms(args, data):
    job = subprocess.run([OPENSSL, "cms", *args], input=data, capture_output=True, timeout=120)
    require(job.returncode == 0 and job.stdout, "CMS encryption or authentication failed")
    return job.stdout


def envelope(batch_id, frame):
    require(re.fullmatch("[0-9a-f]{64}", batch_id) and 0 < len(frame) <= MAX_FRAME,
            "Invalid dispatch identifier or frame size")
    name = f"{batch_id}.{hashlib.sha256(frame).hexdigest()}.cms"
    return name, name.encode() + b"\n" + frame


def decrypt(name, blob, key):
    private(key)
    match = NAME.fullmatch(name)
    require(match and 0 < len(blob) <= MAX_FILE, "Invalid encrypted receipt")
    clear = cms(["-decrypt", "-binary", "-inform", "DER", "-inkey", str(key),
                 "-passin", "pass:"], blob)
    label, _, frame = clear.partition(b"\n")
    require(label == name.encode() and envelope(match[1], frame)[0] == name,
            "Encrypted dispatch identity or response hash differs")
    return frame


def load(path):
    private(path)
    require(NAME.fullmatch(path.name) and 0 < path.stat().st_size <= MAX_FILE, "Invalid receipt")
    return path.read_bytes()


def read(path, key):
    return decrypt(path.name, load(path), key)


def publish(root, name, blob, restore_bytes):
    private(root, directory=True)
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        files = inventory(root)
        previous = files.get(name.split(".")[0])
        if previous:
            require(previous.name == name and load(previous) == blob,
                    "Dispatch already staged with different contents")
            os.fsync(fd)
            return previous
        require(0 < len(blob) <= MAX_FILE, "Unexpected encrypted size")
        capacity(root, files, len(blob), restore_bytes)
        target = root / name
        with NamedTemporaryFile(dir=root, prefix=".pending-") as tmp:
            tmp.write(blob)
            tmp.flush()
            os.fsync(tmp.fileno())
            os.link(tmp.name, target)
        os.fsync(fd)
        require(load(target) == blob, "Published bytes differ")
        return target
    finally:
        os.close(fd)


def stage(root, batch_id, frame, cert, restore_bytes=0):
    private(cert, public=True)
    name, payload = envelope(batch_id, frame)
    require(batch_id not in inventory(root), "Dispatch already staged")
    return publish(root, name, encrypt(cert, payload), restore_bytes)


def encrypt(cert, payload):
    private(cert, public=True)
    return cms(["-encrypt", "-binary", "-aes-256-gcm", "-outform", "DER", "-recip", str(cert),
                "-keyopt", "rsa_padding_mode:oaep", "-keyopt", "rsa_oaep_md:sha256"], payload)


def receive(name, wire, inbox, key, restore_bytes=0):
    digest, separator, blob = wire.partition(b"\n")
    require(separator and digest == hashlib.sha256(blob).hexdigest().encode(), "Transfer hash differs")
    decrypt(name, blob, key)
    return publish(inbox, name, blob, restore_bytes)


def send(source):
    blob = load(source)
    return hashlib.sha256(blob).hexdigest().encode() + b"\n" + blob


def sync(source, inbox, key, restore_bytes=0):
    return receive(source.name, send(source), inbox, key, restore_bytes)


SSH = ("/usr/bin/ssh", "-F", "/dev/null", "-T", "-oBatchMode=yes", "-oStrictHostKeyChecking=yes",
       "-oUpdateHostKeys=no", "-oConnectTimeout=10", "-oClearAllForwardings=yes", "-oForwardAgent=no",
       "-oForwardX11=no", "nash@pi5.local", "/usr/bin/python3", "-I", "-B")


def listing(root):
    return {p.name: hashlib.sha256(load(p)).hexdigest() for p in inventory(root).values()}


def pull(pi_script, pi_root, inbox, key, restore_bytes):
    """One idempotent sync cycle. The Pi retains all originals until independent recovery."""
    for path in (pi_script, pi_root):
        require(re.fullmatch(r"/[a-zA-Z0-9_./-]+", path) and ".." not in Path(path).parts,
                "Unsafe Pi path")
    require(Path(pi_script).name == "pi_stage.py", "Expected the staging helper")
    def fetch(action, path):
        return subprocess.run([*SSH, pi_script, action, path], stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, timeout=300, check=True).stdout

    return pull_inventory(fetch, pi_root, inbox, key, restore_bytes)


def pull_inventory(fetch, pi_root, inbox, key, restore_bytes):
    private(key)
    local = inventory(inbox)
    remote = json.loads(fetch("list", pi_root))
    require(isinstance(remote, dict), "Invalid Pi inventory")
    seen = set()
    for name, digest in remote.items():
        match = NAME.fullmatch(name)
        require(match and match[1] not in seen and isinstance(digest, str)
                and re.fullmatch("[0-9a-f]{64}", digest), "Unexpected Pi inventory entry")
        seen.add(match[1])
    # Use a dedicated inbox per handoff. A shrunken spool could mean a
    # rollback or deletion, so it cannot authorize the next signed gate.
    require(set(local) <= seen, "Pi inventory lost an accepted dispatch")
    copied = 0
    for name, digest in sorted(remote.items()):
        previous = local.get(name.split(".")[0])
        if previous:
            require(previous.name == name and hashlib.sha256(load(previous)).hexdigest() == digest,
                    "Existing inbox differs from Pi")
            read(previous, key)
            continue
        wire = fetch("send", str(Path(pi_root) / name))
        require(wire.startswith(digest.encode() + b"\n"), "Pi inventory changed during transfer")
        receive(name, wire, inbox, key, restore_bytes)
        copied += 1
    return dict(verified=len(remote), copied=copied)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    scan = actions.add_parser("list")
    scan.add_argument("root", type=Path)
    sync_all = actions.add_parser("pull")
    sync_all.add_argument("pi_script")
    sync_all.add_argument("pi_root")
    sync_all.add_argument("inbox", type=Path)
    sync_all.add_argument("key", type=Path)
    sync_all.add_argument("--restore-bytes", type=int, required=True)
    export = actions.add_parser("send")
    export.add_argument("source", type=Path)
    accept = actions.add_parser("receive")
    accept.add_argument("name")
    accept.add_argument("inbox", type=Path)
    accept.add_argument("key", type=Path)
    accept.add_argument("--restore-bytes", type=int, required=True)
    args = parser.parse_args()
    if args.action == "list":
        print(json.dumps(listing(args.root), sort_keys=True))
    elif args.action == "pull":
        print(json.dumps(pull(args.pi_script, args.pi_root, args.inbox, args.key, args.restore_bytes)))
    elif args.action == "send":
        sys.stdout.buffer.write(send(args.source))
    else:
        print(receive(args.name, sys.stdin.buffer.read(MAX_FILE + 66), args.inbox, args.key,
                      args.restore_bytes).name)
