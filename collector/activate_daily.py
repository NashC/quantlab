"""Migrate a verified weekly Pi archive under its systemd service identity, offline."""
import json
import os
import sys
from datetime import date
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import collect as c
import daily_audit


def prepare(root):
    with c.account(root) as quota:
        # Refuse an empty installation or a failed weekly verification.
        if not (root / "weeks").is_dir() or not quota.times:
            raise c.Reject("Weekly collection required")
        weekly = c.collect(root, audit=True)
        today = c.now().astimezone(c.NY).date()
        session = daily_audit.trading_dates(today)
        marker = root / "daily-start.txt"
        dirs = (root / "days", root / "daily-index")
        for path in dirs:
            if path.is_symlink() or (path.exists() and not path.is_dir()):
                raise c.Reject("Invalid daily directory")
        if marker.is_symlink():
            raise c.Reject("Invalid daily activation")
        if marker.exists():
            start = date.fromisoformat(marker.read_text().strip())
            if (marker.read_bytes() != f"{start}\n".encode() or start > today
                    or not quota.checkpoint.exists() or not all(p.is_dir() for p in dirs)):
                raise c.Reject("Incomplete existing activation")
            daily_audit.latest(root, today, quota)
        else:
            if any(path.exists() and any(path.iterdir()) for path in dirs):
                raise c.Reject("Missing activation for daily history")
            if session and c.now() >= daily_audit.window(today)[0]:
                raise c.Reject("Activate before the scheduled close check or on a later date")
            start = today
            for path in dirs:
                c.ensure_directory(path)
            if not quota.checkpoint.exists():
                quota._save()  # Seal the legacy reservations without spending a slot.
            c.write(marker, f"{start}\n".encode())
        return dict(weekly=weekly, start=str(start), budget=quota.status())


if __name__ == "__main__":
    os.umask(0o077)
    print(json.dumps(prepare(Path(os.environ["STATE_DIRECTORY"])), sort_keys=True))
