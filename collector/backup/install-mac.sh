#!/bin/sh
# Run from the collector/backup directory. The two init operations are manual, once per vault.
set -eu
umask 077
cd "$(dirname "$0")"
base="$HOME/Library/Application Support/QuantLab/Backup"
domain="gui/$(id -u)"
python=/opt/homebrew/bin/python3.13
test -x "$python"
test -x /opt/homebrew/bin/restic
install -d -m 700 "$base/bin"
case "${1-}" in
    --alerts-only) test -f "$base/bin/backup.py" ;;
    --stage|"") install -m 600 ../collect.py ../actions.py ../daily.py ../daily_audit.py ../universe.py \
                  ../revisions.py ../xnys.txt ../quantlab-eodhd.service ../quantlab-eodhd.timer \
                  ../quantlab-eodhd-daily.service ../quantlab-eodhd-daily.timer \
                  ../quantlab-eodhd-actions.service ../quantlab-eodhd-actions.timer quantlab-export.socket quantlab-export@.service backup.py "$base/bin/" ;;
    *) exit 2 ;;
esac
install -m 600 quality.py daily_quality.py alerts.py "$base/bin/"
if [ "${1-}" = "--stage" ]; then
    exit 0
fi
test -f "$base/collector.restic/config"
mkdir -p "$HOME/Library/LaunchAgents"
install_agent() {
    label="local.quantlab.$1"
    plist="$HOME/Library/LaunchAgents/$label.plist"
    "$python" -I - "$label" "$plist" "$base" "$@" <<'PY'
import os, plistlib, sys
from pathlib import Path
label, path, base, job, *minutes = sys.argv[1:]
spec = dict(Label=label, ProcessType="Background", RunAtLoad=True,
            ProgramArguments=["/opt/homebrew/bin/python3.13", "-I", "-B", f"{base}/bin/{job}.py"],
            StartCalendarInterval=[dict(Minute=int(m)) for m in minutes], Umask=0o077)
temp = Path(path + ".new")
temp.write_bytes(plistlib.dumps(spec))
os.replace(temp, path)
PY
    plutil -lint "$plist"
    if launchctl print "$domain/$label" >/dev/null 2>&1; then
        launchctl bootout "$domain/$label"
    fi
    launchctl bootstrap "$domain" "$plist"
}
if [ "${1-}" != "--alerts-only" ]; then
    install_agent backup 35
fi
install_agent alerts 10 40
