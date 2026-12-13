#!/bin/sh
# Arm a single midnight UTC rollover. No recurring launch calendar or sudo changes.
set -eu
umask 077
test "$#" -eq 2
cd "$(dirname "$0")/.."
app="$HOME/Library/Application Support/QuantLab"
python="$app/HistoryTools/bin/python"
base="$app/HistorianResume"
test -x "$python"
"$python" -I -B - "$base" "$python" "$1" "$2" <<'PY'
import os, plistlib, shutil, sys
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
base, python = map(Path,sys.argv[1:3])
vintage, day = map(date.fromisoformat,sys.argv[3:])
start = datetime.combine(day,time.min,UTC)
if not (vintage < day and start-timedelta(minutes=80) <= datetime.now(UTC) < start):
    raise SystemExit("Arm during the 80 minutes before the specified UTC rollover")
if not (Path.home()/".quantlab/providers/eodhd/world"/f"{vintage}.sqlite").is_file():
    raise SystemExit("Existing archive required")
if str(day) != sys.argv[4] or str(vintage) != sys.argv[3]:
    raise SystemExit("Use YYYY-MM-DD dates")
base.mkdir(mode=0o700,exist_ok=True)
if base.is_symlink() or base.stat().st_mode & 0o077 or (base/f"{day}.started").exists():
    raise SystemExit("Check private directory or existing session")
release = base/str(day)
release.mkdir(mode=0o700)
shutil.copytree("src/quantlab",release/"quantlab",ignore=shutil.ignore_patterns("__pycache__","*.pyc"))
config = dict(Label=f"local.quantlab.historian-{day}", RunAtLoad=True, KeepAlive=False,
              ProgramArguments=["/usr/bin/caffeinate","-i",str(python),"-I","-S","-B",
                                str(release/"quantlab/historian_resume.py"),str(vintage),str(day)],
              StandardErrorPath=str(release/"errors.log"),Umask=0o077)
with (release/"session.plist").open("xb") as f:
    plistlib.dump(config,f)
PY
plist="$base/$2/session.plist"
/usr/bin/plutil -lint "$plist"
/bin/launchctl bootstrap "gui/$(id -u)" "$plist"
