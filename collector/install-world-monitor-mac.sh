#!/bin/sh
# Install an offline reader independently of the downloader, backup jobs and editable checkout.
set -eu
umask 077
cd "$(dirname "$0")/.."
base="$HOME/Library/Application Support/QuantLab"
label=local.quantlab.world-maintenance
release="$base/WorldMaintenance-v4"
plist="$HOME/Library/LaunchAgents/$label.plist"
python="$release/venv/bin/python"
case "${1:-}" in
    --stage)
        "$base/HistoryTools/bin/python" -I -S -B - "$release" "$python" "$label" <<'PY'
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

release = Path(sys.argv[1])
if release.parent.resolve() != release.parent or release.parent.stat().st_mode & 0o077:
    raise SystemExit("Check private QuantLab folder")
release.mkdir(mode=0o700)
sources = subprocess.check_output(["git", "ls-files", "src/quantlab/*.py"], text=True).splitlines()
for source in sorted(set(sources + ["src/quantlab/historian_window.py", "src/quantlab/world_monitor.py",
                                    "src/quantlab/world_quality.py", "src/quantlab/world_venue_coverage.py"])):
    target = release / Path(source).relative_to("src")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
for name in ("collect", "daily", "daily_audit", "history_request", "revisions", "universe",
             "backup/backup", "backup/audit_world", "backup/audit_history"):
    source = Path("collector") / (name + ".py")
    target = release / source
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
config = dict(Label=sys.argv[3], ProcessType="Background", Umask=0o077,
              StartCalendarInterval=dict(Minute=50),
              ProgramArguments=[sys.argv[2], "-I", "-B", str(release/"quantlab/world_monitor.py"), "--scheduled"],
              StandardErrorPath=str(release/"errors.log"))
with (release/"monitor.plist").open("xb") as stream:
    plistlib.dump(config, stream)
PY
        UV_PROJECT_ENVIRONMENT="$release/venv" uv sync --locked --offline --no-install-project
        /usr/bin/plutil -lint "$release/monitor.plist"
        "$python" -I -B - "$release" <<'PYTHON'
import sys
sys.path.insert(0, sys.argv[1])
from quantlab import historian_window, world_monitor, world_trade_dates, world_venue_coverage
world_monitor.audit_module()
import history_request
PYTHON
        ;;
    --activate)
        test ! -e "$plist"
        test ! -L "$plist"
        /usr/bin/plutil -lint "$release/monitor.plist"
        /usr/bin/install -m 600 "$release/monitor.plist" "$plist"
        /bin/launchctl bootstrap "gui/$(id -u)" "$plist"
        /bin/launchctl print "gui/$(id -u)/$label" | head -20
        ;;
    --upgrade)
        /usr/bin/plutil -lint "$release/monitor.plist"
        "$python" -I -B - "$release" "$plist" "$label" <<'PY'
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
previous = {str(release.parent / f"WorldMaintenance-v{version}/venv/bin/python") for version in (1, 2, 3)}
saved = release / "previous-monitor.plist"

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
    raise SystemExit("Expected a private installed maintenance plist")
old = plist.read_bytes()
old_config = plistlib.loads(old)
if old_config["Label"] != label or old_config["ProgramArguments"][0] not in previous:
    raise SystemExit("Expected a version 1, 2 or 3 maintenance worker")
new = (release / "monitor.plist").read_bytes()
state = launch("print", job, capture_output=True, text=True).stdout
# Match the job's top-level fields, which precede the nested environment.
fields = {line.strip() for line in state.splitlines() if line.startswith("\t") and not line.startswith("\t\t")}
if not {"active count = 0", "state = not running", f"program = {old_config['ProgramArguments'][0]}"} <= fields:
    raise SystemExit("Wait for the installed maintenance worker to be idle")
try:
    with saved.open("xb") as stream:
        stream.write(old)
        stream.flush()
        os.fsync(stream.fileno())
except FileExistsError:
    if saved.is_symlink() or saved.read_bytes() != old:
        raise SystemExit("Saved rollback plist differs from the active maintenance plist")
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
    *) echo 'Use --stage, then --activate for a fresh install or --upgrade for versions 1 through 3' >&2; exit 2 ;;
esac
