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
    test -z "$(git status --porcelain -- src/quantlab collector/install-study-readiness-mac.sh uv.lock pyproject.toml .python-version)"
    python3 -IB - "$release" "$label" <<'PY'
from pathlib import Path
import plistlib
import sys

release, label = Path(sys.argv[1]), sys.argv[2]
if release.parent.resolve() != release.parent or release.parent.stat().st_mode & 0o077:
    raise SystemExit("Use the private QuantLab application support directory")
release.mkdir(mode=0o700)
config = dict(Label=label, ProcessType="Background", Umask=0o077, RunAtLoad=True,
              StartCalendarInterval=dict(Minute=12),
              ProgramArguments=[str(release / "venv/bin/python"), "-IB", "-m", "quantlab",
                                "explore", "studies", "check", "--wait-for-writer",
                                "--maintenance-status", str(release.parent / "Market/Historian/maintenance/status.json")],
              StandardErrorPath=str(release / "errors.log"))
with (release / "readiness.plist").open("xb") as stream:
    plistlib.dump(config, stream)
PY
    UV_PROJECT_ENVIRONMENT="$release/venv" uv sync --locked --offline --no-install-project
    # Build explicitly. Reusing a cached local wheel can silently install an
    # earlier revision if only the Python sources or report styles changed.
    uv build --offline --wheel --out-dir "$release"
    uv pip install --offline --no-deps --python "$release/venv/bin/python" "$release"/quantlab-*.whl
    /usr/bin/plutil -lint "$release/readiness.plist"
    "$release/venv/bin/python" -IB - "$release" <<'PY'
import plistlib
from pathlib import Path
import subprocess
import sys
import quantlab
release = Path(sys.argv[1])
package = Path(quantlab.__file__).resolve().parent
if not package.is_relative_to(release) or not all(
    (package / f"explore_{name}.css").is_file() for name in ("report", "workspace")
):
    raise SystemExit("Incomplete standalone installation")
tracked = subprocess.check_output(["git", "ls-files", "-z", "src/quantlab"], text=True)
for name in tracked.split("\0"):
    source = Path(name)
    if source.suffix in {".py", ".css"}:
        target = package / source.relative_to("src/quantlab")
        if target.read_bytes() != source.read_bytes():
            raise SystemExit(f"Staged file differs from checkout: {name}")
args = plistlib.loads((release / "readiness.plist").read_bytes())["ProgramArguments"]
subprocess.run([*args, "--help"], cwd=release, check=True)
(release / "tested").touch(exist_ok=False)
PY
    ;;
  --activate)
    test -f "$release/tested"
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
