from datetime import date
from decimal import Decimal
from html import escape
import json
from pathlib import Path
import tempfile
from unittest import TestCase

from quantlab.gold_issuer_acquire import extract, retrieve, JOBS


class Acquisition(TestCase):
    def page(self, dates=(20200615, 20210615), prefix="$"):
        table = {"exDate": {"name": "exDate", "value": dates},
                 "totalDistribution": {"fullName": "performance.distributions.table.totalDistribution",
                                       "value": ["0.4941", "0.7"], "prefix": [prefix, prefix]}}
        return ("<title>ETF | IEV</title> US4642878619 " +
                escape(json.dumps(table, separators=(",", ":")))).encode()

    def test_issuer_table_and_cutoff(self):
        self.assertEqual(extract("US-IEV", self.page()), {date(2020, 6, 15): Decimal(".4941")})

    def test_reject_misaligned_or_ambiguous_rows(self):
        for page in (self.page((20200615,)), self.page((20200615, 20200615)),
                     self.page(prefix="CAD"), self.page()*2, self.page().replace(b"IEV", b"IDV"),
                     self.page().replace(b"US4642878619", b"US4642884484")):
            with self.assertRaises(ValueError):
                extract("US-IEV", page)

    def test_cash_excludes_reinvestment(self):
        cols = "ExDate PayableDate RecordDate CashDistribution TotalDistribution ReinvestedDistribution"
        head = "".join(f'<th class="col{x} col{i}">' for i,x in enumerate(cols.split()))
        page = ('<title>ETF | XIN</title> 46428L100 <table id="allDistroTable">'+head+'</table>').encode()
        row = [{"raw": 20191220}, {}, {}]+[{"display":"CAD "+str(v),"raw":v} for v in (.2,.3,.1)]
        table = json.dumps({"all.table":{"aaData":[row]}}).encode()
        self.assertEqual(extract("TO-XIN", page, table), {date(2019,12,20):Decimal(".2")})

    def test_offline_cache_does_not_accept_unverified_bytes(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)
            (path/"US-IEV").write_bytes(self.page())
            (path/"US-IEV.json").write_text(json.dumps({"url":JOBS["US-IEV"][1],"sha256":"wrong"}))
            with self.assertRaises(ValueError):
                retrieve(path,"US-IEV",False)

    def test_reject_ambiguous_date_and_duplicate_fields(self):
        for raw in (self.page((2020615, 20210615)),
                    self.page().replace(b'&quot;name&quot;:', b'&quot;name&quot;:0,&quot;name&quot;:')):
            with self.assertRaises(ValueError):
                extract("US-IEV", raw)
