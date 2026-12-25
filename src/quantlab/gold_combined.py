"""Join pinned holiday marks to reviewed distributions without changing fills."""
import csv
from hashlib import sha256

from quantlab.gold_exchange_days import schedule_source
from quantlab.gold_lab import fingerprint

RETURNS = "eff7a90540957152f4267bdc01e24e5e98850f11ae8938b80374aef3d11861d9"


MADRID = "dab31eacc008168edd171a4f2b594b8e580c684edee2d297f2d2cd60e076ab6f"


def snapshot(reviewed_stamp, path):
    digest = fingerprint(path)
    if digest not in (RETURNS, MADRID):
        raise ValueError("Unverified calendar returns")
    return sha256(f"calendar-v1:{reviewed_stamp}:{digest}".encode()).hexdigest()


def extend(db, path, market, scope, marks, notes):
    if market not in ("PA", "MC"):
        return
    days = scope["days"]
    with path.open(newline="") as stream:
        for row in csv.DictReader(stream):
            if row["basis"] != "documented" or row["market"] != market:
                continue
            key, i = int(row["id"]), int(row["session_index"])
            value = float(row["economic_return"])
            if (not 0 < i < len(days)
                    or days[i] != row["date"] or not -.5 < value < 1
                    or i > scope["last"].get(str(key), -1) or (key, i) in marks):
                raise ValueError("Invalid or overlapping calendar mark")
            if db.execute("select 1 from tape where id=? and i=?", [key, i]).fetchone():
                raise ValueError("Calendar mark would overwrite a traded close")
            marks[key, i] = value
            notes[key, i] = dict(kind="calendar", code=f"Listing {key}", day=days[i],
                                 sources=[schedule_source(market, int(days[i][:4]))], economic_return=value)
