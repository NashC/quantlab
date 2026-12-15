#!/bin/sh
# Install the read-only reviewer after both live EODHD checks and the reviewed release.
set -eu
umask 077
cd "$(dirname "$0")/.."
app="$HOME/Library/Application Support/QuantLab"
python="$app/WorldMaintenance-v4/venv/bin/python"
exec "$python" -I -B - "$app" "$@" <<'PY'
import argparse
import io
import json
import os
import plistlib
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory

parser = argparse.ArgumentParser()
parser.add_argument("app", type=Path)
mode = parser.add_mutually_exclusive_group(required=True)
mode.add_argument("--check", action="store_true")
mode.add_argument("--activate", action="store_true")
parser.add_argument("accepted_batch", type=Path)
args = parser.parse_args()
app = args.app
market = app / "Market/Historian"
maintenance = market / "maintenance"
output = market / "batch-review"
label = "local.quantlab.world-batch-review"
domain = f"gui/{os.getuid()}"
plist = Path.home() / "Library/LaunchAgents" / f"{label}.plist"
quality_name = "batch-quality.json.gz"
acceptance_name = "acceptance.json"
baseline_name = "venue-coverage-baseline.json.gz"
sys.path.insert(0, str(Path.cwd() / "src"))
from quantlab import world_quality
from quantlab.historian import require

accepted = args.accepted_batch
require(accepted.is_dir() and not accepted.is_symlink() and accepted.stat().st_mode & 0o077 == 0,
        "Expected a private live acceptance directory")
for name in (acceptance_name, quality_name):
    source = accepted / name
    require(source.is_file() and not source.is_symlink() and source.stat().st_mode & 0o077 == 0,
            "Expected a private live acceptance file")
proof = json.loads((accepted / acceptance_name).read_bytes())
quality = world_quality.read_snapshot(accepted / quality_name)["report"]
checkpoint = quality["checkpoint"]
if not (quality["projection_verified"] is True and proof["state"] == "live_checks_passed"
        and proof["checkpoint"] == checkpoint["responses"] > 8784
        and proof["queue"]["histories_with_new_receipts"] > 0 and proof["research_authorized"] is False):
    parser.error("Both checks must pass on a newly verified batch before activation")
require(world_quality.read_snapshot(maintenance / baseline_name)["report"]["checkpoint"]["responses"] == 8784,
        "Initial baseline does not match the reviewed acquisition checkpoint")
if args.check:
    print(json.dumps(dict(state="seed_verified", responses=proof["checkpoint"])))
    raise SystemExit(0)

def git(*cmd):
    return subprocess.check_output(["git", *cmd])

release_id = git("rev-parse", "HEAD").decode().strip()
git("merge-base", "--is-ancestor", release_id, "origin/main")
require(app.resolve() == app and app.stat().st_mode & 0o077 == 0, "Expected the private QuantLab directory")
release = app / "WorldBatchReview" / release_id
job = f"{domain}/{label}"
wrapper = """\
import subprocess
import sys
from datetime import datetime

now = datetime.now()
remaining = (49 - now.minute) * 60 - now.second
if sys.argv[-1] == "--help":
    remaining = 900
if remaining < 60:
    sys.exit(0)
entry = (
    "import sys; sys.path.insert(0,sys.argv.pop(1)); "
    "from quantlab.world_batch_review import main; main()"
)
try:
    sys.exit(subprocess.run([sys.executable, "-I", "-B", "-c", entry, *sys.argv[1:]],
                            timeout=min(900, remaining)).returncode)
except subprocess.TimeoutExpired:
    sys.exit("Batch review timed out before the maintenance window. Retrying at the next schedule.")
"""
config = dict(
    Label=label, ProcessType="Background", Umask=0o077, RunAtLoad=True,
    StartCalendarInterval=dict(Minute=5),
    ProgramArguments=[sys.executable, "-I", "-B", "-c", wrapper, str(release / "src"),
                      "--maintenance", str(maintenance), "--database",
                      str(market / f"world-{checkpoint['vintage']}-v{checkpoint['schema']}.duckdb"),
                      "--output", str(output), "--seed", str(release / "seed"),
                      "--baseline", str(release / baseline_name), "--address", "US:BNE", "2015", "2026"],
    StandardErrorPath=str(release / "errors.log"),
)
plist_bytes = plistlib.dumps(config)

def launch(*cmd, **options):
    return subprocess.run(["/bin/launchctl", *cmd], **options)

require(not plist.is_symlink() and not release.is_symlink(), "Unexpected link at the deployment path")
release.parent.mkdir(mode=0o700, exist_ok=True)
require(release.parent.resolve() == release.parent and release.parent.stat().st_mode & 0o077 == 0,
        "Expected a private release directory")
if not release.exists():
    with TemporaryDirectory(dir=release.parent) as scratch:
        staged = Path(scratch) / "release"
        seed = staged / "seed"
        seed.mkdir(parents=True, mode=0o700)
        shutil.copyfile(accepted / acceptance_name, seed / acceptance_name)
        shutil.copyfile(accepted / quality_name, seed / quality_name)
        shutil.copyfile(maintenance / baseline_name, staged / baseline_name)
        with tarfile.open(fileobj=io.BytesIO(git("archive", release_id, "src/quantlab")), mode="r:") as archive:
            archive.extractall(staged, filter="data")
        subprocess.run([sys.executable, "-I", "-B", "-c", wrapper, str(staged / "src"), "--help"],
                       check=True, stdout=subprocess.DEVNULL)
        (staged / "review.plist").write_bytes(plist_bytes)
        staged.rename(release)
output.mkdir(mode=0o700, exist_ok=True)
require(output.resolve() == output and output.stat().st_mode & 0o077 == 0,
        "Expected a private batch review output directory")
require((release / "review.plist").read_bytes() == plist_bytes,
        "The existing release has different launch settings")
if plist.exists():
    require(plist.stat().st_mode & 0o077 == 0 and plist.read_bytes() == plist_bytes,
            "A different batch-review agent is already installed")
else:
    with plist.open("xb") as stream:
        stream.write(plist_bytes)
if launch("print", job, capture_output=True).returncode:
    try:
        launch("bootstrap", domain, str(plist), check=True)
    except subprocess.CalledProcessError:
        plist.unlink(missing_ok=True)
        raise
launch("print", job, check=True, stdout=subprocess.DEVNULL)
print(json.dumps(dict(state="activated", responses=proof["checkpoint"], release=release_id, label=label)))
PY
