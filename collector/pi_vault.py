"""Back up one immutable Pi spool object and independently restore its exact bytes.

Production requires a dedicated external SFTP server, provisioned separately.
Provide a private dedicated SSH identity. Pin a public or RFC1918 IPv4
address and ED25519 key (one OpenSSH record beside the private password
file at <password_file>.known_hosts), and the full restic repository ID from
trusted provisioning. The system operator must attest separate storage and test
emergency access before cutover. Host and repository checks cannot attest physical
storage isolation. Use a dedicated service account, never the Pi research vault.
No initialization, deletion, schedule changes or provider access in protect().
"""
import hashlib
import ipaddress
import json
import os
import re
import secrets
import shlex
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

GIB = 1 << 30
HEX = re.compile("[0-9a-f]{64}")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def _private(path):
    require(path.resolve() == path and path.is_file() and path.stat().st_uid == os.getuid()
            and not path.stat().st_mode & 0o077 and not path.parent.stat().st_mode & 0o077,
            "Expected a private regular file in a private directory")


def _remote(repository, password_file, identity_file):
    match = re.fullmatch(r"sftp:([a-z_][a-z0-9_-]*)@([0-9.]+):(/[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*)", repository)
    require(match, "Expected a dedicated numeric external SFTP endpoint")
    user, address, _ = match.groups()
    ip = ipaddress.IPv4Address(address)
    lan = any(ip in ipaddress.IPv4Network(subnet) for subnet in
              ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
    require(lan or (ip.is_global and not ip.is_multicast and not ip.is_reserved),
            "External SFTP address required")
    _private(identity_file)
    require(not identity_file.samefile(password_file), "Use a dedicated SSH identity")
    _private(password_file)
    pins = password_file.with_name(password_file.name + ".known_hosts")
    _private(pins)
    record = pins.read_text().strip().split()
    require(len(record) == 3 and record[:2] == [address, "ssh-ed25519"], "Missing unique SSH host key pin")
    local = Path("/etc/ssh/ssh_host_ed25519_key.pub").read_text().split()
    require(len(local) >= 2 and local[0] == "ssh-ed25519" and local[1] != record[2],
            "Backup server must differ from the collector")
    command = ["/usr/bin/ssh", "-T", "-F", "/dev/null", "-oBatchMode=yes", "-oConnectTimeout=10",
               "-oIdentitiesOnly=yes", "-oIdentityAgent=none", "-i", str(identity_file),
               "-oHostKeyAlgorithms=ssh-ed25519", "-oStrictHostKeyChecking=yes", "-oUpdateHostKeys=no",
               "-oGlobalKnownHostsFile=/dev/null", f"-oUserKnownHostsFile={pins}",
               "-oForwardAgent=no", "-oClearAllForwardings=yes", "-s", f"{user}@{address}", "sftp"]
    return ["-o", "sftp.command=" + shlex.join(command)]


def _client(binary, repository, password_file, options, *, s3_keys=None):
    env = {"HOME": str(Path.home()), "PATH": "/usr/bin:/bin", "LANG": "C"}
    if s3_keys is not None:
        require(re.fullmatch(r"s3:https://[0-9a-f]{32}\.r2\.cloudflarestorage\.com/quantlab-pi-pilot/v1",
                             repository), "Unexpected R2 pilot endpoint")
        env["AWS_ACCESS_KEY_ID"], env["AWS_SECRET_ACCESS_KEY"] = s3_keys

    def run(*args, stream=None):
        result = subprocess.run([binary, "--no-cache", "--repo", repository,
                                 "--password-file", str(password_file), *options, *args],
                                stdin=stream if stream is not None else subprocess.DEVNULL,
                                capture_output=True, timeout=600,
                                env=env)
        require(result.returncode == 0, "Restic operation failed. Retain the sealed object.")
        return result.stdout
    return run


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _pin(repository_id, run):
    require(HEX.fullmatch(repository_id) and json.loads(run("cat", "config"))["id"] == repository_id,
            "Unexpected restic repository")


def preflight(*, repository, repository_id, password_file, identity_file):
    """Require a reachable and authenticated vault before a new reservation."""
    options = _remote(repository, password_file, identity_file)
    run = _client("/usr/bin/restic", repository, password_file, options)
    _pin(repository_id, run)


def workspace(spool):
    parent = spool.parent
    require(parent.stat().st_dev == spool.stat().st_dev and not parent.stat().st_mode & 0o077
            and parent.stat().st_uid == os.getuid(), "Expected a private restore workspace")
    return parent


def _roundtrip(sealed, expected, repository_id, run):
    _private(sealed)
    size = sealed.stat().st_size
    require(0 < size <= 256 << 20 and HEX.fullmatch(expected) and _digest(sealed) == expected,
            "Sealed object does not match its receipt")
    _pin(repository_id, run)
    # The Mac decryptor authenticates the original batch and frame digests
    # in the filename. Preserve both in the independent repository.
    name = sealed.name
    require(re.fullmatch(r"[a-f0-9]{64}\.[a-f0-9]{64}\.cms", name), "Invalid sealed receipt name")
    with sealed.open("rb") as stream:
        output = run("backup", "--json", "--stdin", "--stdin-filename", name,
                     "--host", "quantlab-pi-stage", "--tag", expected, stream=stream)
    rows = [json.loads(line) for line in output.splitlines()]
    summaries = [row for row in rows if row.get("message_type") == "summary"]
    require(len(summaries) == 1 and HEX.fullmatch(summaries[0].get("snapshot_id", "")),
            "Missing unique snapshot ID")
    snapshot = summaries[0]["snapshot_id"]
    # Use the private sibling directory on the same volume. Temporary restore
    # contents must never appear in the published spool during a Mac pull.
    parent = workspace(sealed.parent)
    with tempfile.TemporaryDirectory(dir=parent, prefix=".restore-") as folder:
        run("restore", snapshot, "--verify", "--target", folder)
        path = Path(folder) / name
        require(list(Path(folder).iterdir()) == [path] and path.resolve() == path and path.is_file()
                and path.stat().st_size == size and _digest(path) == expected and _digest(sealed) == expected,
                "Restored object differs from the sealed receipt")
    return dict(repository_id=repository_id, snapshot=snapshot, filename=name, sha256=expected, bytes=size,
                restored_at=datetime.now(timezone.utc).isoformat(), restored=True)


def protect(sealed, *, repository, repository_id, password_file, identity_file, expected_sha256):
    """Return proof only after remote restore. The caller holds the stage lock."""
    _private(sealed)
    options = _remote(repository, password_file, identity_file)
    require(shutil.disk_usage(sealed.parent).free > 51 * GIB + sealed.stat().st_size,
            "Insufficient space for a verified restore")
    run = _client("/usr/bin/restic", repository, password_file, options)
    proof = _roundtrip(sealed, expected_sha256, repository_id, run)
    return dict(proof, rehearsal=False, verified=True)


def _rehearse(sealed, scratch):
    """Exercise a fresh disposable repository. This can never authorize dispatch."""
    scratch.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory(dir=scratch) as temp:
        password = Path(temp) / "password"
        with password.open("x") as output:
            password.chmod(0o600)
            output.write(secrets.token_hex(32))
        run = _client(shutil.which("restic"), str(Path(temp) / "repo"), password, [])
        run("init")
        repository_id = json.loads(run("cat", "config"))["id"]
        proof = _roundtrip(sealed, _digest(sealed), repository_id, run)
        return dict(proof, rehearsal=True, verified=False)
