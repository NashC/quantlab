#!/bin/sh
# Start while sudo is available. The session accepts work only from this pipe.
set -eu
test "$#" -eq 1
case "$1" in
    ????-??-??) ;;
    *) exit 2 ;;
esac
exec /usr/bin/systemd-run --quiet --pipe --wait --collect --service-type=exec \
    --unit=quantlab-historian-session \
    -p DynamicUser=yes -p User=quantlab-eodhd -p StateDirectory=quantlab-eodhd \
    -p StateDirectoryMode=0700 -p UMask=0077 -p RuntimeMaxSec=5h -p LimitCORE=0 \
    -p NoNewPrivileges=yes -p PrivateTmp=yes -p ProtectHome=yes -p ProtectSystem=strict \
    -p LoadCredentialEncrypted=eodhd_token:/etc/credstore.encrypted/quantlab-eodhd.cred \
    /usr/bin/python3 -I -B /opt/quantlab-collector/historian_session.py "$1"
