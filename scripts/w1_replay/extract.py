import sqlite3, json, zlib, csv, glob, sys, hashlib
from datetime import datetime
from fractions import Fraction

c = sqlite3.connect("file:../archive/2026-12-13.sqlite?mode=ro&immutable=1", uri=True)
if c.execute("select count(*) from responses").fetchone()[0] != 565752:
    raise ValueError("Wrong receipt checkpoint")
out = csv.writer(sys.stdout)
out.writerow(
    ["market", "id", "code", "fetched", "factor_after_cutoff", "events", "issue"]
)
for file in sorted(
    glob.glob("breadth-v14/directory.csv") + glob.glob("breadth-v*/*/directory.csv")
):
    market = "US" if file.count("/") == 1 else file.split("/")[1]
    for r in csv.DictReader(open(file)):
        code = r["code"]
        job, f = c.execute(
            "select job,received from responses where rowid=?", (int(r["id"]),)
        ).fetchone()
        if job != f"eod {market} {code}":
            raise ValueError("Price receipt mismatch")
        cutoff = f[:10]
        total = Fraction(1)
        history = {}
        issue = ""
        try:
            rec, sha, rows, blob = c.execute(
                "select received,sha256,rows,original_zlib from responses where job=?",
                (f"splits {market} {code}",),
            ).fetchone()
            raw = zlib.decompress(blob)
            if hashlib.sha256(raw).hexdigest() != sha or rec[:10] < cutoff:
                raise ValueError("Invalid receipt")
            records = json.loads(raw)
            if len(records) != rows:
                raise ValueError("Incomplete schedule")
            seen = set()
            for item in records:
                date = item["date"]
                datetime.strptime(date, "%Y-%m-%d")
                if date > cutoff:
                    continue
                if date in seen:
                    raise ValueError("Duplicate ex-date")
                seen.add(date)
                a, b = map(Fraction, item["split"].split("/"))
                if a <= 0 or b <= 0:
                    raise ValueError("Invalid split")
                if date > "2020-12-31":
                    total *= a / b
                else:
                    history[date] = str(a / b)
        except (ValueError, TypeError, KeyError, ZeroDivisionError, zlib.error) as e:
            issue = type(e).__name__
        out.writerow(
            [
                market,
                r["id"],
                code,
                cutoff,
                str(total),
                json.dumps(history, sort_keys=True),
                issue,
            ]
        )
