"""Independent Mac refresh. A failed refresh must never look current."""
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import health
import warehouse as w


def main():
    os.umask(0o077)
    manifest = None
    try:
        manifest = w.load(version=w.refresh())
    except Exception:
        # Retain the previous manifest for forensics but mark these pages unavailable.
        print("Market refresh failed. Check the local backup and market store.", file=sys.stderr)
    now = datetime.now(UTC)
    status = health.read(w.b.BASE / "status.json")
    health.update(w.ROOT, manifest, status, now, health.alerts.report(now))
    return int(manifest is None)


if __name__ == "__main__":
    raise SystemExit(main())
