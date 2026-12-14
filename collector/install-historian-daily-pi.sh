#!/bin/sh
# Run from the private staging directory on the existing Pi deployment.
set -eu
umask 077
cd "$(dirname "$0")"
test "$(id -u)" = 0
app=/opt/quantlab-collector
units=/etc/systemd/system
test -f "$app/subscription.json"
test -f /etc/credstore.encrypted/quantlab-eodhd.cred
test -e /var/lib/quantlab-eodhd/.quota.json
test ! -e "$units/quantlab-historian.socket"
test ! -e "$units/quantlab-historian@.service"
test ! -e "$app/historian_daily.py"
test ! -e "$app/historian_request.py.before-daily"
systemd-analyze verify --man=no ./quantlab-historian.socket ./quantlab-historian@.service
install -o root -g root -m 644 "$app/historian_request.py" "$app/historian_request.py.before-daily"
for name in historian_request.py historian_daily.py; do
    tmp=$(mktemp "$app/$name.XXXXXXXX")
    install -o root -g root -m 644 "$name" "$tmp"
    mv -T "$tmp" "$app/$name"
done
install -o root -g root -m 644 quantlab-historian.socket quantlab-historian@.service "$units/"
systemctl daemon-reload
systemctl enable --now quantlab-historian.socket
systemctl is-active quantlab-historian.socket
stat -c '%U %a %n' /run/quantlab-historian.sock
