#!/bin/sh
# Install root-owned beside the Pi collector. Only the request line crosses stdin.
set -eu
test "$#" -eq 0
exec /usr/bin/systemd-run --quiet --pipe --wait --collect --service-type=exec \
    -p DynamicUser=yes -p User=quantlab-eodhd -p StateDirectory=quantlab-eodhd \
    -p StateDirectoryMode=0700 -p UMask=0077 -p RuntimeMaxSec=240 -p LimitCORE=0 \
    -p NoNewPrivileges=yes -p PrivateTmp=yes -p ProtectHome=yes -p ProtectSystem=strict \
    -p LoadCredentialEncrypted=eodhd_token:/etc/credstore.encrypted/quantlab-eodhd.cred \
    /usr/bin/python3 -I -B /opt/quantlab-collector/historian_request.py
