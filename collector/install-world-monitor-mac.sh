#!/bin/sh
# Install an offline reader independently of the downloader, backup jobs and editable checkout.
set -eu
umask 077
cd "$(dirname "$0")/.."
base="$HOME/Library/Application Support/QuantLab"
label=local.quantlab.world-maintenance
release="$base/WorldMaintenance-v1"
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
for source in sorted(set(sources + ["src/quantlab/world_monitor.py"])):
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
from quantlab import world_monitor
world_monitor.audit_module()
import history_request
PYTHON
        "$python" -I -B "$release/quantlab/world_monitor.py"
        ;;
    --activate)
        test ! -e "$plist"
        test ! -L "$plist"
        /usr/bin/plutil -lint "$release/monitor.plist"
        "$python" -I -B "$release/quantlab/world_monitor.py" --status
        /usr/bin/install -m 600 "$release/monitor.plist" "$plist"
        /bin/launchctl bootstrap "gui/$(id -u)" "$plist"
        /bin/launchctl print "gui/$(id -u)/$label" | head -20
        ;;
    *) echo 'Use --stage then --activate' >&2; exit 2 ;;
esac
