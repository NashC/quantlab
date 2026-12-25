import csv
from unittest.mock import patch
from hashlib import sha256
from pathlib import Path
import tempfile
import unittest

from quantlab.gold_documents import cached, link
from quantlab.gold_price_sources import assess, korea, InvalidRange


class SourceReview(unittest.TestCase):
    def test_volume_and_neighbors(self):
        data = """[['날짜', '시가', '고가', '저가', '종가', '거래량', '외국인소진율'],
        ["20170921",1,1,1,1,10,0],["20170922",2,2,2,2,10,0],["20170925",3,3,3,3,10,0]]""".encode()
        days=["2017-09-21","2017-09-22","2017-09-25"]
        r=dict(day=days[1],prior="1",close="",next="3")
        self.assertEqual(assess(r,korea(data),days),"candidate only")
        self.assertEqual(assess(dict(r,close="1"),korea(data),days),"close differs")
        self.assertEqual(assess(dict(r,next="1"),korea(data),days),"neighbor review")
        self.assertEqual(assess(r,korea(data.replace(b"2,10",b"2,0")),days),"no source volume")
        with self.assertRaises(InvalidRange):
            korea(data.replace(b"2,2,2,2,10",b"2,2,2,3,10"))
        with self.assertRaises(ValueError):
            korea(data.replace(b"20170921",b"20170922"))

    def test_closure_only_matches_same_venue_and_date(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            (p/"documents.csv").write_text("market,code,day,finding,check,sha256,source\nPSE,*,2020-01-13,closure,matched,x,y\n")
            (p/"price_review.csv").write_text("market,id,code,day,hits\nPSE,1,A,2020-01-13,2\nUS,2,B,2020-01-13,3\nPSE,3,C,2020-01-14,1\n")
            (p/"cash.csv").write_text("market,id,code,day,trials\nPSE,4,D,2020-01-13,2\n")
            with self.assertRaises(ValueError):
                link(p,p/"cash.csv")
            with patch("quantlab.gold_documents.DOCUMENTS",{"PSE":("y","x","PSE","*","2020-01-13",(),"closure")}), patch(
                    "quantlab.gold_documents.PRICES",sha256((p/"price_review.csv").read_bytes()).hexdigest()), patch(
                    "quantlab.gold_documents.EVENTS",sha256((p/"cash.csv").read_bytes()).hexdigest()):
                link(p,p/"cash.csv")
                (p/"cash.csv").write_text("changed")
                with self.assertRaisesRegex(ValueError,"queue"):
                    link(p,p/"cash.csv")
            with (p/"linked_evidence.csv").open() as f:
                self.assertEqual([x["id"] for x in csv.DictReader(f)],["1"])
            with self.assertRaises(ValueError):
                cached(p/"absent","",False,100)
