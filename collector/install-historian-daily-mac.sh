#!/bin/sh
# Build a private standalone release. Refuse to replace a loaded release.
set -eu
umask 077
cd "$(dirname "$0")/.."
app="$HOME/Library/Application Support/QuantLab"
python="$app/HistoryTools/bin/python"
label=local.quantlab.historian-daily
release="$app/HistorianResume/daily-2026-12-15"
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
    *) echo 'Use --stage then --activate' >&2; exit 2 ;;
esac
