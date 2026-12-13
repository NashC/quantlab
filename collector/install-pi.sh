#!/bin/sh
# Upgrade the existing weekly archive. Leave the daily timer off until Mac verification.
set -eu
umask 077
cd "$(dirname "$0")"
app=/opt/quantlab-collector
units=/etc/systemd/system
state=/var/lib/quantlab-eodhd
test "$(id -u)" = 0
test -f /etc/credstore.encrypted/quantlab-eodhd.cred
test -d "$state/weeks"
test -d "$app/versions"
cmp xnys.txt "$app/xnys.txt"
cmp quantlab-eodhd.service "$units/quantlab-eodhd.service"
cmp quantlab-eodhd.timer "$units/quantlab-eodhd.timer"
cmp backup/quantlab-export.socket "$units/quantlab-export.socket"
systemctl is-active --quiet quantlab-export.socket
systemctl is-active --quiet quantlab-eodhd.timer
test "$(systemctl show -p ActiveState --value quantlab-eodhd.service)" = inactive
if systemctl is-active --quiet quantlab-eodhd-actions.timer ||
   systemctl is-active --quiet quantlab-eodhd-actions.service ||
   systemctl is-active --quiet quantlab-eodhd-daily.timer ||
   systemctl is-active --quiet quantlab-eodhd-daily.service; then
    echo "Pause the action and daily timers and wait for any collection to finish before upgrading." >&2
    exit 1
fi
systemd-analyze verify --man=no ./quantlab-eodhd-daily.service ./quantlab-eodhd-daily.timer \
    ./quantlab-eodhd-actions.service ./quantlab-eodhd-actions.timer ./backup/quantlab-export.socket ./backup/quantlab-export@.service

# Never truncate a hard-linked historical source when replacing the executable.
publish() {
    temp=$(mktemp "$2.XXXXXXXX")
    install -o root -g root -m 644 "$1" "$temp"
    mv -T "$temp" "$2"
}
preserve() {
    digest=$(sha256sum "$1" | cut -d' ' -f1)
    version="$app/versions/$digest.py"
    if [ -f "$version" ]; then
        cmp "$1" "$version"
    else
        publish "$1" "$version"
    fi
}

(
    flock -n 9
    /usr/bin/python3 -I -B ./collect.py --verify "$state"
    # Replay the entire existing daily archive with the candidate verifier before
    # touching live code. Use the installed version directory as data only.
    if [ -e "$state/daily-start.txt" ] || systemctl is-enabled --quiet quantlab-eodhd-daily.timer; then
        /usr/bin/python3 -I -B - "$state" "$app" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd()))
import collect, daily, daily_audit
root = Path(sys.argv[1])
daily.check_activation(root, collect.now().astimezone(collect.NY).date())
# Historical modules are never imported.
daily_audit.verify(root, versions=Path(sys.argv[2]) / "versions")
PY
    fi
    modules="collect.py actions.py daily.py daily_audit.py revisions.py universe.py"
    for source in $modules; do
        if [ -f "$app/$source" ]; then preserve "$app/$source"; fi
        preserve "$source"
    done
    for source in $modules; do
        publish "$source" "$app/$source"
    done
    publish activate_daily.py "$app/activate_daily.py"
    for unit in quantlab-eodhd-actions.service quantlab-eodhd-actions.timer quantlab-eodhd-daily.service quantlab-eodhd-daily.timer; do
        publish "$unit" "$units/$unit"
    done
) 9<"$state/.lock"

# Use the same dynamic identity and private state mount as both collectors.
# The migration has no network or token. An interrupted preparation is repeatable.
systemd-run --quiet --wait --pipe --collect --property=DynamicUser=yes \
    --property=User=quantlab-eodhd --property=StateDirectory=quantlab-eodhd \
    --property=StateDirectoryMode=0700 --property=PrivateNetwork=yes \
    --property=NoNewPrivileges=yes --property=ProtectSystem=strict \
    --property=ProtectHome=yes --property=RuntimeMaxSec=2min \
    /usr/bin/python3 -I -B "$app/activate_daily.py"
systemd-run --quiet --wait --pipe --collect --property=DynamicUser=yes \
    --property=User=quantlab-eodhd --property=StateDirectory=quantlab-eodhd \
    --property=StateDirectoryMode=0700 --property=PrivateNetwork=yes \
    --property=NoNewPrivileges=yes --property=ProtectSystem=strict \
    --property=ProtectHome=yes --property=RuntimeMaxSec=5min \
    /usr/bin/python3 -I -B "$app/actions.py" --prepare
publish backup/quantlab-export@.service "$units/quantlab-export@.service"
systemctl daemon-reload
systemctl is-active quantlab-eodhd.timer quantlab-export.socket
echo "Verify a fresh encrypted Mac restore before enabling quantlab-eodhd-daily.timer and quantlab-eodhd-actions.timer."
