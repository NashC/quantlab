#!/bin/sh
# The scheduled process only refreshes coverage. Scoring requires the manual run command.
set -eu
umask 077
cd "$(dirname "$0")/.."
base="$HOME/Library/Application Support/QuantLab"
label=local.quantlab.study-readiness
plist="$HOME/Library/LaunchAgents/$label.plist"
uid=$(/usr/bin/id -u)
revision=$(git rev-parse HEAD)
release="$base/StudyReadiness-$revision"
case "${1:-}" in
  --stage)
    test -z "$(git status --porcelain -- src/quantlab uv.lock pyproject.toml .python-version)"
    python3 -IB - "$release" "$label" <<'PY'
from pathlib import Path
import plistlib
import subprocess
import sys

release, label = Path(sys.argv[1]), sys.argv[2]
if release.parent.resolve() != release.parent or release.parent.stat().st_mode & 0o077:
    raise SystemExit("Use the private QuantLab application support directory")
release.mkdir(mode=0o700)
for path in subprocess.check_output(["git", "ls-files", "src/quantlab"], text=True).splitlines():
    if Path(path).suffix not in {".py", ".css"}:
        continue
    target = release / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(Path(path).read_bytes())
config = dict(Label=label, ProcessType="Background", Umask=0o077, RunAtLoad=True,
              StartCalendarInterval=dict(Minute=12),
              ProgramArguments=[str(release / "venv/bin/python"), "-IB", "-c",
                                "import sys; sys.path.insert(0, sys.argv.pop(1)); from quantlab.cli import main; main()",
                                str(release / "src"), "explore", "studies", "check"],
              StandardErrorPath=str(release / "errors.log"))
with (release / "readiness.plist").open("xb") as stream:
    plistlib.dump(config, stream)
PY
    UV_PROJECT_ENVIRONMENT="$release/venv" uv sync --locked --offline --no-install-project
    /usr/bin/plutil -lint "$release/readiness.plist"
    "$release/venv/bin/python" -IB - "$release" <<'PY'
import plistlib
from pathlib import Path
import subprocess
import sys
args = plistlib.loads((Path(sys.argv[1]) / "readiness.plist").read_bytes())["ProgramArguments"]
subprocess.run([*args, "--help"], check=True)
PY
    ;;
  --activate)
    /usr/bin/plutil -lint "$release/readiness.plist"
    test ! -e "$plist" && test ! -L "$plist" || exit 1
    /bin/ln "$release/readiness.plist" "$plist"
    if ! /bin/launchctl bootstrap "gui/$uid" "$plist"; then
        /bin/unlink "$plist"
        exit 1
    fi
    ;;
  --status)
    /bin/launchctl print "gui/$uid/$label"
    ;;
  --deactivate)
    test "$release/readiness.plist" -ef "$plist"
    /bin/launchctl bootout "gui/$uid" "$plist"
    /bin/unlink "$plist"
    ;;
  *)
    echo "Use --stage, --activate, --status or --deactivate" >&2
    exit 2
    ;;
esac
