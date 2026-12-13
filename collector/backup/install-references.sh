#!/bin/sh
# Upgrade a working Mac installation. No key creation, launchd changes or Pi writes.
set -eu
umask 077
cd "$(dirname "$0")/../.."
base="$HOME/Library/Application Support/QuantLab"
python=/opt/homebrew/bin/python3.13
test -z "$(git status --porcelain)"
version=$(git rev-parse HEAD)
runtime="$base/ReferenceTools/$version"
test -f "$base/Backup/research.json"
test -x "$base/MarketTools/venv/bin/python"
test -x "$python"
if test -e "$base/Backup/references.paused"; then
    echo "Reference collection is paused. Restore references.enabled before upgrading." >&2
    exit 1
fi
mkdir -p "$base/ReferenceTools"
# Never rebuild the running release in place during a repeated installation.
if ! test -f "$base/Backup/references.enabled" || test "$(cat "$base/Backup/references.enabled")" != "$version"; then
    UV_PROJECT_ENVIRONMENT="$runtime" uv sync --locked --offline --no-editable --reinstall-package quantlab --python "$python"
fi
"$runtime/bin/python" -I -B -c 'from quantlab import reference_monitor as r
import sys
from pathlib import Path
installed = Path(r.__file__).parent
assert installed.is_relative_to(Path(sys.prefix)), "expected installed package"
for src in Path("src/quantlab").rglob("*.py"):
    assert src.read_bytes() == (installed / src.relative_to("src/quantlab")).read_bytes(), src'
"$python" -I -B - "$base" "$version" <<'PY'
import fcntl
import os
from pathlib import Path
import sys
import tempfile

base, version = Path(sys.argv[1]), sys.argv[2]
vault = base / "Backup"
tools = base / "MarketTools"
files = {}
for name in ("backup.py", "alerts.py"):
    for folder in (vault / "bin", tools / "collector/backup"):
        files[folder / name] = Path("collector/backup", name).read_bytes()
for name in ("health.py", "health.css"):
    files[tools / "market" / name] = Path("market", name).read_bytes()
marker = vault / "references.enabled"
files[marker] = (version + "\n").encode()


def replace(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(content)
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name, path)


with (vault / "backup.lock").open("a") as lock:
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    old = {p: p.read_bytes() for p in files if p != marker or p.exists()}
    rollback = Path(tempfile.mkdtemp(dir=base, prefix="Rollback-References-"))
    for p, data in old.items():
        dest = rollback / p.relative_to(base)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    try:
        for p, data in files.items():
            replace(p, data)
    except Exception:
        for p, data in old.items():
            replace(p, data)
        if marker not in old:
            marker.unlink(missing_ok=True)
        raise
    print("Previous files saved in", rollback)
PY
