"""Private Mac LaunchAgent for two independent, append-only-by-policy Restic histories."""
import argparse
import fcntl
import hashlib
import io
import json
import os
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

HOME = Path.home()
BASE = HOME / "Library/Application Support/QuantLab/Backup"
LAB = HOME / ".quantlab"
AUTHORITY = HOME / "..quantlab-trend-v1-2016-2025"
ROOTS = (LAB, AUTHORITY)
PROTECTION_VERSION = 3
BACKUP_TOOLS = Path(__file__).resolve().parent
# Only the source checkout splits the verifier and quality programs. Never
# search the parent of an incomplete installed release for executable code.
TOOLS = (BACKUP_TOOLS.parent if BACKUP_TOOLS.name == "backup"
         and BACKUP_TOOLS.parent.name == "collector" and not (BACKUP_TOOLS / "collect.py").exists()
         else BACKUP_TOOLS)
sys.path.insert(0, str(TOOLS))
import collect

RESTIC = "/opt/homebrew/bin/restic"
HOST = "nash@pi5.local"
SSH = ["/usr/bin/ssh", "-F", "/dev/null", "-T", "-oBatchMode=yes",
       "-oStrictHostKeyChecking=yes", "-oUpdateHostKeys=no", "-oConnectTimeout=10",
       "-oServerAliveInterval=15", "-oServerAliveCountMax=3", "-oClearAllForwardings=yes",
       "-oForwardAgent=no", "-oForwardX11=no", "-oPermitLocalCommand=no"]
REPOS = {"collector": str(BASE / "collector.restic"),
         "research": f"sftp:{HOST}:/home/nash/.quantlab-vault/research"}
ENV = {"HOME": str(HOME), "PATH": "/usr/bin:/bin:/opt/homebrew/bin", "LANG": "en_US.UTF-8"}
SECURITY = "/usr/bin/security"
GIB = 1 << 30
MAX_EXPORT = 512 << 20
DAILY_MODULES = ("collect.py", "daily.py", "daily_audit.py", "revisions.py", "universe.py")
DAILY_DEPLOYMENT = {*DAILY_MODULES, ".quota.json", "daily-start.txt",
                    "quantlab-eodhd-daily.service", "quantlab-eodhd-daily.timer"}
ACTION_DEPLOYMENT = {"actions.py", "quantlab-eodhd-actions.timer", "quantlab-eodhd-actions.service"}
DATE = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
MEMBER = re.compile(
    rf"calls/{DATE}-(?:[0-9]{{2}}|[1-9][0-9]{{2}})|weeks/{DATE}/"
    r"(?:started|receipt|failure|missed|(?:SPY|BIL)-(?:eod|div|splits))\.json"
    rf"|actions/index-{DATE}\.json|actions/start\.txt|actions/{DATE}/"
    r"(?:started|receipt|failure|(?:QQQ|IWM|EFA|EEM|TLT|IEF|GLD|VNQ)-(?:eod|div|splits))\.json"
    rf"|daily-index/{DATE}\.json|days/{DATE}/"
    r"(?:started|receipt|failure|(?:SPY|BIL)-(?:eod|div|splits)|"
    r"(?:QQQ|IWM|EFA|EEM|TLT|IEF|GLD|VNQ)-eod)\.json"
    r"|versions/[0-9a-f]{64}\.py|xnys\.txt|quantlab-eodhd\.(?:service|timer)"
)


class Failure(Exception):
    """Only use fixed messages safe for the status file."""


def require(ok, reason):
    if not ok:
        raise Failure(reason)


def run(args, *, data=None, timeout=900, label="command"):
    result = subprocess.run(args, input=data, capture_output=True, timeout=timeout,
                            cwd=BASE, env=ENV)
    require(result.returncode == 0, f"{label} failed ({result.returncode})")
    return result.stdout


def key_args(name):
    return ["-s", f"quantlab.backup.{name}", "-a", "restic"]


def provision(name):
    # Never put a password on the command line, in a file, or in the environment.
    lookup = [SECURITY, "find-generic-password", *key_args(name)]
    result = subprocess.run(lookup, capture_output=True, env=ENV)
    if result.returncode == 44:  # errSecItemNotFound
        password = secrets.token_hex(32)
        line = shlex.join(["add-generic-password", *key_args(name), "-w", password])
        run([SECURITY, "-i"], data=(line + "\n").encode(), label="Keychain create")
        saved = run([*lookup, "-w"], label="Keychain read").strip()
        require(secrets.compare_digest(saved, password.encode()), "Keychain mismatch")
    else:
        require(result.returncode == 0, "Keychain unavailable")
    restic(name, "init")


def restic(name, command, *args, data=None):
    password = shlex.join([SECURITY, "find-generic-password", *key_args(name), "-w"])
    options = [RESTIC, "--repo", REPOS[name], "--password-command", password]
    if name == "research":
        options.extend(["-o", "sftp.command=" + shlex.join([*SSH, "-s", HOST, "sftp"])])
    return run([*options, command, *args], data=data, label=f"restic {command}")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def manifest(root, paths):
    result = {}
    for folder in paths:
        require(folder.is_dir() and not folder.is_symlink(), "missing source directory")
        for parent, dirs, files in folder.walk(on_error=raise_walk):
            for item in sorted(dirs + files):
                path = parent / item
                require(not path.is_symlink(), "unexpected symlink")
                lower = item.casefold()
                require(lower not in (".env", ".ssh", "eodhd_token") and
                        not lower.endswith((".cred", ".key", ".pem")) and not lower.startswith(".env."),
                        "possible credential in archive")
                if path.is_dir():
                    continue
                require(path.is_file(), "unexpected file type")
                with path.open("rb") as stream:
                    if item == ".lock":
                        try:
                            fcntl.flock(stream, fcntl.LOCK_SH | fcntl.LOCK_NB)
                        except BlockingIOError:
                            raise Failure("research writer active, retry next hour") from None
                    result[str(path.relative_to(root))] = hashlib.file_digest(stream, "sha256").hexdigest()
    return result


def raise_walk(error):
    raise error


def fingerprint(entries):
    return sha(json.dumps(entries, sort_keys=True).encode())


def verify_daily(folder, seen):
    require(DAILY_DEPLOYMENT <= seen.keys()
            and (folder / "days").is_dir() and (folder / "daily-index").is_dir(),
            "incomplete daily deployment evidence")
    for module in DAILY_MODULES:
        require(f"versions/{seen[module]}.py" in seen, "missing deployed daily code")
    for receipt in folder.glob("days/*/receipt.json"):
        for digest in json.loads(receipt.read_bytes())["code"].values():
            require(f"versions/{digest}.py" in seen, "missing historical daily code")
    raw = run([sys.executable, "-I", "-B", str(TOOLS / "daily.py"), "--verify", str(folder)],
              label="offline daily verification")
    return dict(start=(folder / "daily-start.txt").read_text().strip(), **json.loads(raw))


def inspect_export(data, folder, *, daily=None, subscriptions=None):
    # Only decode explicitly allowed regular files. Never execute the Pi's copy of the code.
    require(0 < len(data) <= MAX_EXPORT and data.endswith(bytes(1024)), "incomplete export")
    require(not folder.exists(), "restore destination already exists")
    folder.mkdir(mode=0o700)
    seen = {}
    directories = set()
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as archive:
        for member in archive:
            name = member.name
            if member.isdir():
                require(re.fullmatch(rf"calls|versions|daily-index|(?:weeks|days|actions)(?:/{DATE})?", name)
                        and name not in directories and member.size == 0, "unexpected export directory")
                directories.add(name)
                (folder / name).mkdir(parents=True, exist_ok=True)
                continue
            # A broad correction can create thousands of per-field revision entries.
            limit = 8 << 20 if name.startswith("days/") and name.endswith("/receipt.json") else 2_000_000
            require(member.isreg() and member.sparse is None and name not in seen
                    and (name in DAILY_DEPLOYMENT or name in ACTION_DEPLOYMENT or MEMBER.fullmatch(name))
                    and 0 <= member.size <= limit, "unexpected export member")
            path = folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            raw = archive.extractfile(member).read()
            seen[name] = sha(raw)
            if name.startswith("versions/"):
                require(path.stem == seen[name], "collector version hash mismatch")
            path.write_bytes(raw)
        require(not any(data[archive.offset:]) and len(data) - archive.offset >= 1024,
                "truncated or concatenated export")
    require("quantlab-eodhd.timer" in seen and "quantlab-eodhd.service" in seen
            and "collect.py" in seen and f"versions/{seen['collect.py']}.py" in seen
            and seen.get("xnys.txt") == sha((TOOLS / "xnys.txt").read_bytes()),
            "missing deployment evidence")
    receipts = sorted(folder.glob("weeks/*/receipt.json"))
    reservations = []
    counts = {}
    try:
        for call in sorted(folder.glob("calls/*"), key=collect.call_order):
            day, index = collect.call_order(call)
            record = json.loads(call.read_bytes())
            at = collect.validate_reservation(record, date.fromisoformat(day), index)
            require(index == counts.get(day, 0) and (not reservations or at > reservations[-1]),
                    "invalid call history")
            counts[day] = index + 1
            reservations.append(at)
            if subscriptions is not None and "subscription" in record:
                policies = subscriptions.setdefault(day, [])
                if record["subscription"] not in policies:
                    policies.append(record["subscription"])
    except (collect.Reject, KeyError, ValueError, TypeError):
        raise Failure("invalid call history") from None
    require(receipts, "missing receipt history")
    for receipt in receipts:
        info = json.loads(receipt.read_bytes())
        start = datetime.fromisoformat(json.loads((receipt.parent / "started.json").read_bytes())["started"])
        end = datetime.fromisoformat(info["completed"])
        require(sum(start <= at <= end for at in reservations) >= 6, "incomplete call history")
        version = info["code"]
        require(f"versions/{version}.py" in seen, "missing historical collector")
    run([sys.executable, "-I", "-B", str(TOOLS / "collect.py"), "--verify", str(folder)],
        label="offline collector verification")
    history = {k: v for k, v in seen.items()
               if k.startswith(("calls/", "weeks/", "versions/", "days/", "daily-index/", "actions/"))
               or k == "daily-start.txt"}
    if ((DAILY_DEPLOYMENT - {"collect.py"}) & seen.keys()
            or (folder / "days").exists() or (folder / "daily-index").exists()):
        report = verify_daily(folder, seen)
        if daily is not None:
            daily.update(report)
        # Also retain empty attempt directories left by an interrupted writer.
        for day in (folder / "days").iterdir():
            history[f"days/{day.name}/"] = sha(b"")
    if ACTION_DEPLOYMENT & seen.keys() or (folder / "actions").exists():
        require(ACTION_DEPLOYMENT <= seen.keys() and "actions/start.txt" in seen
                and DAILY_DEPLOYMENT <= seen.keys() and f"versions/{seen['actions.py']}.py" in seen,
                "missing supplemental deployment evidence")
        raw = run([sys.executable, "-I", "-B", str(TOOLS / "actions.py"), "--verify", str(folder)],
                  label="offline supplemental verification")
        if daily is not None:
            daily["actions"] = json.loads(raw)
        for day in (folder / "actions").iterdir():
            if day.is_dir():
                history[f"actions/{day.name}/"] = sha(b"")
    return history, receipts[-1].parent.name


def inventory(name, previous):
    rows = json.loads(restic(name, "snapshots", "--json"))
    ids = {row["id"] for row in rows}
    require(all(re.fullmatch("[a-f0-9]{64}", item) for item in ids), "invalid snapshot ID")
    if previous:
        expected = set(previous.get("verified_ids", [])) | {previous["snapshot"]}
        require(expected <= ids, "verified snapshot missing")
        require(any(row["id"] == previous["snapshot"] and
                    "quantlab-" + previous["digest"] in (row.get("tags") or [])
                    for row in rows), f"{name} snapshot tag mismatch")
    elif rows:
        require((BASE / f"{name}.pending").exists(), "missing local checkpoint, review repository")
    return rows


def snapshot(name, previous, rows, digest, args, data):
    # Restic clocks can differ. Reuse an interrupted upload only after a fresh restore.
    if previous and previous["digest"] == digest:
        return previous["snapshot"]
    tag = "quantlab-" + digest
    pending = BASE / f"{name}.pending"
    if pending.exists():
        candidate = json.loads(pending.read_bytes())
        if candidate.get("digest") == digest and any(
                row["id"] == candidate.get("id") and tag in (row.get("tags") or [])
                for row in rows):
            return candidate["id"]
    # A failed Restic upload may still create a partial snapshot with the right tag.
    # Only IDs acknowledged by a successful process qualify for a retry.
    save(pending, {"digest": digest})
    output = restic(name, "backup", "--json", "--tag", tag, *args, data=data)
    summaries = [row for row in map(json.loads, output.splitlines()) if row["message_type"] == "summary"]
    require(len(summaries) == 1 and re.fullmatch("[a-f0-9]{64}", summaries[0].get("snapshot_id", "")),
            "backup did not confirm a snapshot ID")
    identifier = summaries[0]["snapshot_id"]
    save(pending, {"id": identifier, "digest": digest})
    return identifier


def needs_restore(previous, digest, force):
    if force or not previous or previous["digest"] != digest:
        return True
    elapsed = datetime.now(UTC) - datetime.fromisoformat(previous["restored"])
    return elapsed < timedelta(0) or elapsed >= timedelta(days=7)


def protect_history(prior, current):
    require(all(current.get(k) == v for k, v in prior.items()), "saved history lost or changed")


def replay_checksum(result):
    # Detect accidental damage to the local replay cache between full restores.
    keys = ("snapshot", "digest", "history", "through", "daily", "quota", "restored")
    if "subscriptions" in result:
        keys += ("subscriptions",)
    return fingerprint({k: result.get(k) for k in keys})


def restored_evidence(head, digest, folder):
    restored = restic("collector", "dump", head, "/collector.tar")
    require(sha(restored) == digest, "restored collector hash mismatch")
    daily = {}
    subscriptions = {}
    history, through = inspect_export(restored, folder, daily=daily, subscriptions=subscriptions)
    result = dict(snapshot=head, digest=digest, history=history, through=through, restored=stamp())
    if subscriptions:
        result["subscriptions"] = subscriptions
    if daily:
        result["daily"] = daily
        result["quota"] = json.loads((folder / ".quota.json").read_bytes())
    result["replay_checksum"] = replay_checksum(result)
    return result


def protect_quota(previous, folder):
    # A crash can leave more reservations than confirmed slots. Confirmed slots
    # cannot disappear, and a cooldown clears only on a subsequent reservation.
    prior = previous.get("quota")
    if prior is None:
        return
    current = json.loads((folder / ".quota.json").read_bytes())
    require(current["count"] >= prior["count"], "quota checkpoint rolled back")
    if current["count"] == prior["count"] and prior["retry_at"]:
        require(current["retry_at"] and datetime.fromisoformat(current["retry_at"]) >=
                datetime.fromisoformat(prior["retry_at"]), "quota cooldown rolled back")


def collector(previous, force, tmp):
    command = ("/usr/bin/nc -d -U -w 120 /run/quantlab-export.sock"
               f" | /usr/bin/head -c {MAX_EXPORT + 1}")
    data = run([*SSH, HOST, command], timeout=155, label="Pi export")
    require(0 < len(data) <= MAX_EXPORT, "Pi export unavailable or too large")
    digest = sha(data)
    rows = inventory("collector", previous)
    if previous:
        if previous.get("replay_checksum") != replay_checksum(previous):
            # Upgrade older checkpoints and repair stale summaries using the
            # independent vault before trusting the Pi's current history.
            prior = restored_evidence(previous["snapshot"], previous["digest"], tmp / "prior")
            protect_history(previous["history"], prior["history"])
            previous = {**{k: previous[k] for k in ("verified_ids", "checked_all") if k in previous},
                        **prior}
    if not needs_restore(previous, digest, force):
        return previous
    require(shutil.disk_usage(tmp).free > GIB + 2 * len(data), "low space for collector restore")
    history, _ = inspect_export(data, tmp / "source")
    protect_history(previous.get("history", {}), history)
    protect_quota(previous, tmp / "source")
    head = snapshot("collector", previous, rows, digest,
                    ["--host", "pi5", "--stdin", "--stdin-filename", "collector.tar"], data)
    del data
    return restored_evidence(head, digest, tmp / "restored")


def reference_due(when):
    """Latest 18:00 New York weekday. The actual launch runs at minute 35."""
    local = when.astimezone(ZoneInfo("America/New_York"))
    due = local.replace(hour=18, minute=0, second=0, microsecond=0)
    if local < due:
        due -= timedelta(days=1)
    # No current-year file is expected on New Year's Day or its Monday observance.
    while due.weekday() >= 5 or (due.month == 1 and (due.day == 1 or due.day == 2 and due.weekday() == 0)):
        due -= timedelta(days=1)
    return due


def reference_release():
    marker = BASE / "references.enabled"
    try:
        if marker.is_symlink():
            return "invalid"
        version = marker.read_text().strip()
    except FileNotFoundError:
        # Missing configuration on an installed system must not silently turn
        # off collection. Pausing requires an explicit marker.
        pause = BASE / "references.paused"
        if pause.is_file() and not pause.is_symlink():
            return None
        return "invalid" if (BASE.parent / "ReferenceTools").is_dir() else None
    except (OSError, ValueError):
        return "invalid"
    return version if re.fullmatch("[0-9a-f]{40}", version) else "invalid"


def reference_job(version, home, due=None):
    """Only installed code runs. Never import Python from the restore tree."""
    try:
        require(re.fullmatch("[0-9a-f]{40}", version), "invalid reference release")
        python = BASE.parent / "ReferenceTools" / version / "bin/python"
        args = [str(python), "-I", "-B", "-m", "quantlab.reference_monitor", str(home)]
        if due is not None:
            args += ["--collect-due", due.isoformat()]
        report = json.loads(run(args, timeout=120, label="reference job"))
        require(isinstance(report, dict), "invalid reference result")
        return report
    except Exception:
        return None


def reference_inventory_matches(audit, authority):
    """Bind each reported receipt to a file actually present in the verified restore."""
    try:
        prefix = LAB.name + "/history/references/"
        keys = {path.removeprefix(prefix): sha for path, sha in authority.items()
                if path.startswith(prefix) and path != prefix + ".DS_Store"}
        if (audit["captures"] != len(keys) or bool(keys) != bool(audit["series"])
                or any(k != v or not re.fullmatch("[0-9a-f]{64}", k) for k, v in keys.items())):
            return False
        seen = set()
        for name, row in audit["series"].items():
            if (row["series"] != name or row["receipt"] not in keys or row["receipt"] in seen
                    or not isinstance(row["flags"], list) or not all(isinstance(f, str) for f in row["flags"])
                    or type(row["rows"]) is not int or row["rows"] < 1):
                return False
            seen.add(row["receipt"])
            previous = row.get("previous_receipt")
            if previous is not None:
                if previous not in keys or previous in seen:
                    return False
                seen.add(previous)
            observed = datetime.fromisoformat(row["observed"])
            if observed.tzinfo is None or date.fromisoformat(row["last"]) > observed.astimezone(
                    ZoneInfo("America/New_York")).date():
                return False
        return True
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        return False


def reference_status(result, collected, due):
    """Bind the independent data-quality verdict to a successful encrypted restore."""
    try:
        audit = result["reference_audit"]
        rows = audit["series"]
        failed = collected["failed"]
        require(isinstance(failed, list) and set(failed) <= {"curve", "bills"}, "invalid fetch result")
        output = {}
        for name in sorted(set(rows) | {"curve", "bills"}):
            row = rows.get(name)
            if row is None:
                output[name] = dict(state="Missing")
                continue
            flags = list(row["flags"])
            state = "Review" if flags else "Verified"
            if name in ("curve", "bills"):
                observed = datetime.fromisoformat(row["observed"])
                lag = (due.date() - date.fromisoformat(row["last"])).days
                if name in failed:
                    state = "Failed"
                elif observed < due or lag > 4:
                    state = "Stale"
                elif lag > 0:
                    state = "Review"
                    flags.append("Behind target")
            output[name] = dict(row, flags=flags, state=state)
        return dict(ok=True, snapshot=result["snapshot"], due=due.isoformat(),
                    captures=audit["captures"], series=output)
    except (KeyError, TypeError, ValueError, Failure, AttributeError):
        return dict(ok=False, error="reference collection or restore replay unavailable")


def protected_files(entries):
    history = LAB.name + "/history/"
    prefixes = (AUTHORITY.name + "/", LAB.name + "/runs/", LAB.name + "/recovery/",
                LAB.name + "/portfolio-studies/") + tuple(history + name + "/" for name in (
                    "references", "objects", "macro", "releases", "registrations", "market-studies",
                    "action-reviews", "snapshots", "inventories"))
    # Only final names are immutable. Staging files and temporary delivery directories
    # can survive an interrupted write and must not become permanent requirements.
    batch = re.compile(re.escape(LAB.name) + r"/providers/eodhd/historical/[^/]+/"
                       r"(?:plan\.json|[^/]+\.json\.part|delivery/[^/]+\.json)")
    receipt = re.compile(re.escape(history) + r"(?:action-corrections|research)/[0-9a-f]{64}")
    # Seal completed reviews, leaving working notes editable.
    sealed = {path.removesuffix("SHA256SUMS") for path in entries
              if path.startswith((history + "inception-", history + "direction-review-",
                                  history + "independent-closes-", history + "etf-qualification-"))
              and path.endswith("/SHA256SUMS")}
    return {k: v for k, v in entries.items() if not k.endswith(("/.DS_Store", "/.lock"))
            and (k.startswith(prefixes) or batch.fullmatch(k) or receipt.fullmatch(k)
                 or k.rpartition("/")[0] + "/" in sealed)}


def research_checksum(result):
    # Changing the protected set invalidates old cached inventories, even when
    # the live digest has not changed. A changed digest first restores the prior ID.
    fields = ("snapshot", "digest", "authority", "files", "restored", "protection_version")
    if "reference_release" in result:
        fields += ("reference_release", "reference_audit")
    return fingerprint({key: result.get(key) for key in fields})


def restore_research(head, tmp):
    restic("research", "restore", head, "--verify", "--target", str(tmp))
    restored = tmp / HOME.relative_to("/")
    return manifest(restored, [restored / p.name for p in ROOTS])


@contextmanager
def world_read_lock():
    """Keep the acquisition writer out through snapshot and restore verification."""
    folder = LAB / "providers/eodhd/world"
    if not folder.exists():
        yield  # installations without worldwide acquisition
        return
    path = folder / ".lock"
    require(folder.resolve() == folder and not path.is_symlink() and path.is_file(),
            "missing or unsafe worldwide lock")
    with path.open("rb") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Failure("research writer active, retry next hour") from None
        yield


def research(previous, force, tmp):
    with world_read_lock():
        return research_snapshot(previous, force, tmp)


def research_snapshot(previous, force, tmp):
    require((AUTHORITY / "freeze.json").is_file() and (LAB / "runs").is_dir()
            and any(LAB.glob("recovery/*/quantlab.bundle"))
            and any(LAB.glob("recovery/*/uv.lock")), "missing frozen inputs")
    entries = manifest(HOME, ROOTS)
    authority = protected_files(entries)
    digest = fingerprint(entries)
    rows = inventory("research", previous)
    rebuild = bool(previous and (previous.get("protection_version") != PROTECTION_VERSION
                                  or previous.get("research_checksum") != research_checksum(previous)))
    version = reference_release()
    replay_due = version is not None and (
        previous.get("reference_release") != version
        or not reference_inventory_matches(previous.get("reference_audit"), previous.get("authority")))
    if not needs_restore(previous, digest, force or rebuild or replay_due):
        return previous
    required = sum((HOME / path).stat().st_size for path in entries)
    require(shutil.disk_usage(tmp).free > required + GIB, "low space for research restore")
    prior = previous.get("authority", {})
    if rebuild and previous["digest"] != digest:
        # A truncated local map could otherwise let a missing run look like a normal
        # source change. Recover the prior inventory independently before uploading.
        with tempfile.TemporaryDirectory(dir=tmp) as folder:
            old = restore_research(previous["snapshot"], Path(folder))
            require(fingerprint(old) == previous["digest"], "prior research hash mismatch")
            recovered = protected_files(old)
            protect_history(prior, recovered)
            prior = recovered
    protect_history(prior, authority)
    # Keep the upload bound to exactly the reviewed names, including whitespace.
    names = b"".join(os.fsencode(HOME / path) + b"\0" for path in sorted(entries))
    head = snapshot("research", previous, rows, digest,
                    ["--host", "quantlab-mac", "--force", "--files-from-raw", "-"], names)
    if restore_research(head, tmp) != entries:
        # A file could have changed during capture, then reverted to its old bytes.
        save(BASE / "research.pending", {"rejected": head})
        raise Failure("restored research hash mismatch")
    require(manifest(HOME, ROOTS) == entries, "source changed during backup")
    result = dict(snapshot=head, digest=digest, files=len(entries), authority=authority, protection_version=PROTECTION_VERSION,
                  restored=stamp())
    if version is not None:
        result["reference_release"] = version
        audit = reference_job(version, tmp / LAB.relative_to("/"))
        result["reference_audit"] = audit if reference_inventory_matches(audit, authority) else None
    result["research_checksum"] = research_checksum(result)
    return result


def stamp():
    return datetime.now(UTC).isoformat(timespec="seconds")


def save(path, obj):
    with tempfile.NamedTemporaryFile(dir=BASE, delete=False) as stream:
        stream.write(json.dumps(obj, sort_keys=True, indent=2).encode())
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(stream.name, path)
    fd = os.open(BASE, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def due_week(now):
    # A collection is overdue only after the Sunday audit, in the exchange time zone.
    local = now.astimezone(ZoneInfo("America/New_York"))
    sunday = local.date() - timedelta(days=(local.weekday() + 1) % 7)
    if local.weekday() == 6 and (local.hour, local.minute) < (18, 5):
        sunday -= timedelta(weeks=1)
    return sunday - timedelta(days=1)


def daily_status(checkpoint, export_at):
    # Re-evaluate freshness even when the verified archive has not changed.
    try:
        sys.path.insert(0, str(BACKUP_TOOLS))
        import daily_quality
        return daily_quality.status(checkpoint, now=export_at)
    except Exception:
        return dict(ok=False, error="daily quality check unavailable")


def quality_status(through):
    # Never turn a review or a broken analyzer into a failed backup.
    try:
        raw = run([sys.executable, "-I", "-B", str(BACKUP_TOOLS / "quality.py")],
                  timeout=240, label="quality")
        result = json.loads(raw)
        require(result["week"] == through and result["status"] in {"CLEAR", "REVIEW", "INVESTIGATE"},
                "bad quality summary")
        return dict(ok=True, **result)
    except Exception:
        return dict(ok=False, error="quality check unavailable")


def catch_up_due(status, now):
    """A long pass can straddle :35 while launchd coalesces the next start."""
    due = now.replace(minute=35, second=0, microsecond=0)
    if due > now:
        due -= timedelta(hours=1)
    return (all(status[name]["ok"] is True and not status[name].get("pending")
                and not status[name].get("overdue") for name in REPOS)
            and any(datetime.fromisoformat(status[name]["checked"]) < due for name in REPOS))


def backup_pass(verify):
    status = {name: {"ok": False, "pending": True} for name in REPOS}
    save(BASE / "status.json", status)
    for name, job in (("collector", collector), ("research", research)):
        checkpoint = BASE / f"{name}.json"
        previous = {}
        try:
            if checkpoint.exists():
                previous = json.loads(checkpoint.read_bytes())
                history_key = "history" if name == "collector" else "authority"
                require(isinstance(previous, dict) and previous.get(history_key)
                        and previous.get("snapshot") and previous.get("digest"),
                        "invalid checkpoint")
            require(shutil.disk_usage(BASE).free > GIB, "less than 1 GiB free on Mac")
            with tempfile.TemporaryDirectory(prefix="check-", dir=BASE) as tmp:
                export_at = datetime.now(UTC)
                if name == "research":
                    version = reference_release()
                    due = reference_due(export_at)
                    if version is not None:
                        collected = reference_job(version, LAB, due)
                result = job(previous, verify, Path(tmp))
            last_check = previous.get("checked_all", "1970-01-01T00:00:00+00:00")
            elapsed = datetime.now(UTC) - datetime.fromisoformat(last_check)
            if verify or elapsed < timedelta(0) or elapsed >= timedelta(days=7):
                restic(name, "check", "--read-data")
                last_check = stamp()
            result["checked_all"] = last_check
            verified = set(previous.get("verified_ids", []))
            if previous:
                verified.add(previous["snapshot"])
            result["verified_ids"] = sorted(verified | {result["snapshot"]})
            save(checkpoint, result)
            (BASE / f"{name}.pending").unlink(missing_ok=True)
            status[name] = dict(ok=True, checked=stamp(), snapshot=result["snapshot"],
                                restored=result["restored"], checked_all=last_check)
            if name == "collector":
                status[name]["through"] = result["through"]
                status[name]["overdue"] = date.fromisoformat(result["through"]) < due_week(datetime.now(UTC))
            else:
                status[name]["files"] = result["files"]
                if version is not None:
                    status[name]["references"] = reference_status(result, collected, due)
        except Exception as exc:
            reason = str(exc) if isinstance(exc, Failure) else type(exc).__name__
            status[name] = dict(ok=False, checked=stamp(), error=reason)
            if isinstance(previous, dict) and re.fullmatch("[a-f0-9]{64}", str(previous.get("snapshot"))):
                status[name]["last_verified"] = previous["snapshot"]
        if name == "collector" and status[name]["ok"]:
            status[name]["quality"] = quality_status(status[name]["through"])
            if "daily" in result:
                status[name]["export_at"] = export_at.isoformat(timespec="seconds")
                status[name]["daily"] = daily_status(result, export_at)
        if shutil.disk_usage(BASE).free < 5 * GIB:
            status[name]["warning"] = "less than 5 GiB free on Mac"
        save(BASE / "status.json", status)
    return status


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--init", choices=REPOS)
    parser.add_argument("--verify", action="store_true", help="force fresh restore checks")
    args = parser.parse_args()
    BASE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (BASE / "backup.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.init:
            provision(args.init)
            return 0
        status = backup_pass(args.verify)
        # Keep the lock and execute the normal checks at most once more.
        # Never update freshness by relabelling the previous pass.
        if catch_up_due(status, datetime.now(UTC)):
            status = backup_pass(False)
        print(json.dumps(status, sort_keys=True))
        return int(not all(s["ok"] for s in status.values()))


if __name__ == "__main__":
    sys.exit(main())
