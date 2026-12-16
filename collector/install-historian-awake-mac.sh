#!/bin/sh
# Optional companion only. Never replace, start or stop the daily job.
set -eu
umask 077
cd "$(dirname "$0")"
app="$HOME/Library/Application Support/QuantLab"
python="$app/HistoryTools/bin/python"
base="$app/HistorianResume"
release="$base/awake-v1"
label=local.quantlab.historian-awake
plist="$HOME/Library/LaunchAgents/$label.plist"
domain="gui/$(id -u)"
case "${1:-}" in
  --status) "$python" -I -S -B historian_awake.py ;;
  --stage)
    "$python" -I -S -B - "$release" "$python" "$label" <<'PY'
import plistlib
import shutil
import sys
from pathlib import Path

release = Path(sys.argv[1])
if release.parent.resolve() != release.parent or release.parent.stat().st_mode & 0o077:
    raise SystemExit("Check private resume directory")
release.mkdir(mode=0o700)
worker = release / "historian_awake.py"
shutil.copyfile("historian_awake.py", worker)
with (release / "awake.plist").open("xb") as output:
    plistlib.dump(dict(Label=sys.argv[3], RunAtLoad=True, StartInterval=60,
                       ProgramArguments=[sys.argv[2], "-I", "-S", "-B", str(worker), "--protect"]),
                  output)
PY
    /usr/bin/plutil -lint "$release/awake.plist"
    "$python" -I -S -B "$release/historian_awake.py" ;;
  --activate)
    /bin/launchctl print "$domain/local.quantlab.historian-daily" >/dev/null
    cmp historian_awake.py "$release/historian_awake.py"
    /usr/bin/plutil -lint "$release/awake.plist"
    /bin/ln "$release/awake.plist" "$plist"
    /bin/launchctl bootstrap "$domain" "$plist" ;;
  --disable)
    test "$release/awake.plist" -ef "$plist"
    /bin/launchctl bootout "$domain/$label"
    /bin/unlink "$plist" ;;
  *) echo "Use --status, --stage, --activate or --disable" >&2; exit 2 ;;
esac
