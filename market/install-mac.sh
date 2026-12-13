#!/bin/sh
# Independent of the encrypted backup and alert jobs. Use a trusted checkout.
set -eu
umask 077
cd "$(dirname "$0")"
base="$HOME/Library/Application Support/QuantLab"
app="$base/MarketTools"
label=local.quantlab.market
domain="gui/$(id -u)"
plist="$HOME/Library/LaunchAgents/$label.plist"
python=/opt/homebrew/bin/python3.13
test -f "$base/Backup/collector.json"
test -f "$HOME/.quantlab/providers/eodhd/reference.sha256"
test -x "$python"
install -d -m 700 "$app" "$app/market" "$app/collector" "$app/collector/backup"
install -m 600 warehouse.py investigate.py health.py health.css refresh.py pyproject.toml uv.lock "$app/market/"
install -m 600 ../collector/collect.py ../collector/actions.py ../collector/daily.py ../collector/daily_audit.py \
  ../collector/universe.py ../collector/revisions.py ../collector/xnys.txt "$app/collector/"
install -m 600 ../collector/backup/backup.py ../collector/backup/alerts.py \
  ../collector/backup/quality.py ../collector/backup/daily_quality.py "$app/collector/backup/"
(cd "$app/market" && UV_PROJECT_ENVIRONMENT="$app/venv" uv sync --locked --no-build --python "$python")
"$app/venv/bin/python" -I -B "$app/market/refresh.py"
"$python" -I - "$plist" "$label" "$app" <<'PY'
import os, plistlib, sys
from pathlib import Path
path, label, app = sys.argv[1:]
spec = dict(Label=label, ProcessType="Background", RunAtLoad=True,
            ProgramArguments=[app+"/venv/bin/python", "-I", "-B", app+"/market/refresh.py"],
            StartCalendarInterval=dict(Minute=45), Umask=0o077)
tmp = Path(path + ".new")
tmp.write_bytes(plistlib.dumps(spec))
os.replace(tmp, path)
PY
plutil -lint "$plist"
if launchctl print "$domain/$label" >/dev/null 2>&1; then
    launchctl bootout "$domain/$label"
fi
launchctl bootstrap "$domain" "$plist"
