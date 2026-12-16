#!/bin/sh
# Build a private standalone release. Refuse to replace a loaded release.
set -eu
umask 077
cd "$(dirname "$0")/.."
app="$HOME/Library/Application Support/QuantLab"
python="$app/HistoryTools/bin/python"
label=local.quantlab.historian-daily
release="$app/HistorianResume/daily-2026-12-16-v3"
plist="$HOME/Library/LaunchAgents/$label.plist"
case "${1:-}" in
    --stage)
        "$python" -I -S -B - "$release" "$python" "$label" <<'PY'
import plistlib
import shutil
import sys
from pathlib import Path

release = Path(sys.argv[1])
if release.parent.resolve() != release.parent or release.parent.stat().st_mode & 0o077:
    raise SystemExit("Check resume directory permissions")
release.mkdir(mode=0o700)
shutil.copytree("src/quantlab", release/"quantlab", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
for name in ("collect", "daily", "daily_audit", "history_request", "revisions", "universe",
             "backup/backup", "backup/audit_world", "backup/audit_history"):
    source = Path("collector") / (name+".py")
    target = release / source
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
config = dict(Label=sys.argv[3], ProcessType="Background", Umask=0o077,
              StartCalendarInterval=[dict(Minute=m) for m in (0,10,20,42,52)],
              ProgramArguments=["/usr/bin/caffeinate","-i",sys.argv[2],"-I","-S","-B",
                                str(release/"quantlab/historian_daily.py")],
              StandardErrorPath=str(release/"errors.log"))
with (release/"daily.plist").open("xb") as stream:
    plistlib.dump(config, stream)
PY
        /usr/bin/plutil -lint "$release/daily.plist"
        "$python" -I -S -B "$release/quantlab/historian_daily.py" --offline
        ;;
    --activate)
        test ! -e "$plist"
        test ! -L "$plist"
        /usr/bin/plutil -lint "$release/daily.plist"
        "$python" -I -S -B "$release/quantlab/historian_daily.py" --probe
        /usr/bin/install -m 600 "$release/daily.plist" "$plist"
        /bin/launchctl bootstrap "gui/$(id -u)" "$plist"
        /bin/launchctl print "gui/$(id -u)/$label" | head -18
        ;;
    --upgrade)
        # A stage may have been prepared before the latest review. Never
        # activate a worker with a stale implementation or changed audit.
        for name in historian historian_daily historian_resume; do
            cmp "src/quantlab/$name.py" "$release/quantlab/$name.py"
        done
        for name in backup audit_world audit_history; do
            cmp "collector/backup/$name.py" "$release/collector/backup/$name.py"
        done
        /usr/bin/plutil -lint "$release/daily.plist"
        "$python" -I -S -B - "$release" "$plist" "$label" <<'PY'
import fcntl
import os
import plistlib
import subprocess
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

release, plist = map(Path, sys.argv[1:3])
label = sys.argv[3]
domain = f"gui/{os.getuid()}"
job = f"{domain}/{label}"
previous = release.parent / "daily-2026-12-15-v2"

def launch(*args, **kwargs):
    return subprocess.run(["/bin/launchctl", *args], check=True, **kwargs)

def install(content):
    with NamedTemporaryFile(dir=plist.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temporary, plist)
        finally:
            temporary.unlink(missing_ok=True)

if plist.is_symlink() or plist.stat().st_mode & 0o077:
    raise SystemExit("Expected a private installed Historian plist")
old = plist.read_bytes()
new = (release / "daily.plist").read_bytes()
installed, proposed = plistlib.loads(old), plistlib.loads(new)
expected = dict(proposed, StandardErrorPath=str(previous / "errors.log"))
expected["ProgramArguments"] = [*proposed["ProgramArguments"][:-1], str(previous / "quantlab/historian_daily.py")]
if installed != expected or installed["Label"] != label:
    raise SystemExit("Expected the existing daily schedule and original worker")
# Hold the same lock across idle detection and replacement. A scheduled
# launch racing with the installer cannot start a fresh dispatch.
lock = (release.parent / "daily.lock").open("a")
fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
state = launch("print", job, capture_output=True, text=True).stdout
fields = {line.strip() for line in state.splitlines() if line.startswith("\t") and not line.startswith("\t\t")}
if not {"active count = 0", "state = not running", "program = /usr/bin/caffeinate"} <= fields:
    raise SystemExit("Wait for the installed daily worker to be idle")
# Run the full restore audit and non-spending Pi handshake while the old
# worker is idle and cannot change the checkpoint underneath the probe.
subprocess.run([sys.executable, "-I", "-S", "-B", str(release / "quantlab/historian_daily.py"), "--probe"],
               check=True)
saved = release / "previous-daily.plist"
try:
    with saved.open("xb") as stream:
        stream.write(old)
        stream.flush()
        os.fsync(stream.fileno())
except FileExistsError:
    if saved.is_symlink() or saved.read_bytes() != old:
        raise SystemExit("Saved rollback plist differs from the active daily plist")
launch("bootout", job)
try:
    install(new)
    launch("bootstrap", domain, str(plist))
except (OSError, subprocess.CalledProcessError):
    install(old)
    launch("bootstrap", domain, str(plist))
    raise
launch("print", job)
PY
        ;;
    *) echo 'Use --stage, then --activate or --upgrade' >&2; exit 2 ;;
esac
