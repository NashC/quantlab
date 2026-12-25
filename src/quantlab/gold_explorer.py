"""Render a standalone offline explorer from a compiled Gold snapshot."""
from base64 import b64encode
from gzip import compress
from itertools import groupby
import json
from pathlib import Path
import sys

import duckdb

from quantlab.gold_discovery import digest


def render(folder):
    info = json.loads((folder / "manifest.json").read_text())
    src = folder / "gold.parquet"
    key = info["sha256"]["gold.parquet"]
    if key != digest(src):
        raise ValueError("Gold snapshot changed")
    panels = {}
    with duckdb.connect(config={"threads": 2}) as db:
        db.read_parquet(str(src)).create_view("gold")
        if db.sql("select count(*) from gold where fill>'2020-12-31' or signal>=fill").fetchone()[0]:
            raise ValueError("Unexpected signal dates")
        cursor = db.execute("""select market, strftime(fill,'%Y-%m'),code,isin,asset_class,currency,
              signal,fill,px,momentum_63,momentum_126,momentum_252,volatility_63,
              cash_flag,isin_lines,us_member,id,adv from gold order by market,fill,id""")
        rows = iter(cursor.fetchone, None)
        for (market, month), group in groupby(rows, key=lambda r: r[:2]):
            data = json.dumps([r[2:] for r in group], separators=(",", ":"), allow_nan=False, default=str)
            panels.setdefault(market, {})[month] = b64encode(compress(data.encode(), 3, mtime=0)).decode()
        for name in ("silver", "blockers"):
            file = folder / (name + ".parquet")
            if digest(file) != info["sha256"][file.name]:
                raise ValueError("Changed review file")
            db.read_parquet(str(file)).create_view(name)
        reasons = {}
        cursor = db.execute("""select strftime(s.fill,'%Y-%m'), s.code, s.asset_class, s.peer,
               string_agg(cast(b.session as varchar), ', ' order by b.session)
               from silver s left join blockers b using(id,k)
               group by s.id,s.fill,s.code,s.asset_class,s.peer order by 1,2""")
        for month, group in groupby(iter(cursor.fetchone, None), key=lambda r: r[0]):
            raw = json.dumps([r[1:] for r in group], separators=(",", ":")).encode()
            reasons[month] = b64encode(compress(raw, 3, mtime=0)).decode()
    doc = dict(reasons=reasons, coverage=info["coverage"], scope=info["scope"], id=key, panels=panels)
    template = Path(__file__).with_name("gold_explorer.html").read_text()
    (folder / "Gold.html").write_text(template.replace("__DATA__", json.dumps(doc).replace("<", r"\u003c")))


if __name__ == "__main__":
    render(Path(sys.argv[1]))
