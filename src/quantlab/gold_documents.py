"""Collect publicly posted evidence. Output is a review queue, never a trade input."""
import argparse
import csv
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import subprocess

# Match the event, not just the symbol. Human-reviewed document bytes and phrases.
DOCUMENTS = {
    "Ordina": ("https://a.storyblok.com/f/179392/x/30f1ab65a1/final-minutes-agm-ordina-4-april-2019.pdf",
        "e29d3eb1ce0e188e92073bebecfe34eb7712ec89667fe896322f686433298c05",
        "AS","ORDI","2019-04-08",("five (5) euro cents","8 april 2019"),"cash vote"),
    "Ordina2017": ("https://a.storyblok.com/f/179392/x/d952092a69/notulen-ava-ordina-2-mei-2017.pdf",
        "eeff62d6142e88b9c1da3c6a9eb9be351f8e0a7c07e584d379de236d9fd86528",
        "AS","ORDI","2017-05-04",("2 eurocent","4 mei 2017"),"cash vote"),
    "SRBank": ("https://www.sparebank1.no/content/dam/SB1/bank/sor-norge/english/about-us/investor/general_meetings/Innkalling%20generalforsamling%2025.04.13%20engelsk%2C0.pdf",
        "680e6935418aee52c67fc2a312ec71dd93f2b9b135f7e832b01383caaa793d98",
        "OL","SRBNK","2013-04-26",("1.50 per share","26 april 2013"),"agenda only"),
    "Mediaset": ("https://files.mediaset.es/file/10002/2017/09/23/thearchive_423c.pdf",
        "bd04e3de319161fab84b67b71969832e45b897cf5038fd70c251346c1ae165dc",
        "MC","TL5","2011-05-04",("0,24450974","0,19805289"),"hold gross/net"),
    "HLNG": ("https://hoeghevi.com/wp-content/uploads/2024/08/2015_1stQTR_Financial_report_689611.pdf",
        "f8b7a0443d173098f99207ee5b79d6a831f9607f398586c34df86c8ef3b8f9a5",
        "OL","HLNG","2015-05-28",("0.10 per share","28 may 2015"),"hold FX"),
    "PSE": ("https://documents.pse.com.ph/CircularOPSPDF/CN-2020-0002.pdf",
        "10a939dcfd857360a4d665fc41c6d07ed838064e42dbf48dacbdbff6ce344579",
        "PSE","*","2020-01-13",("no trading","january 13, 2020"),"exchange closure"),
    "Elektra": ("https://www.grupoelektra.com.mx/Documents/ES/asambea/acueorda_654419_1.pdf",None,
        "MX","ELEKTRA","2016-03-17",(),"hold net cash"),
}


PRICES = "e7312e04e5d44c417b8623e8d4f5c55353aa74e50a433f3e3be227429cb5838d"
EVENTS = "beb2373b90ac9294a0e3c6c31ca3bd814c66ed2073022bd4ecadd0b187c0da12"


def checked_queue(path, digest):
    from io import StringIO
    data = path.read_bytes()
    if sha256(data).hexdigest()!=digest:
        raise ValueError("Unexpected frozen review queue")
    return list(csv.DictReader(StringIO(data.decode())))


def cached(path, url, fetch, limit):
    if path.is_symlink():
        raise ValueError("Unexpected cache link")
    if not path.exists() and fetch:
        data = subprocess.check_output(["curl","-q","-fsS","--max-time","35","--max-filesize",
                                        str(limit),url],timeout=40)
        if not 0<len(data)<=limit:
            raise ValueError("Invalid response size")
        with path.open("xb") as f:
            f.write(data)
    if not path.is_file() or not 0<path.stat().st_size<=limit:
        raise ValueError("Missing or oversized response")
    return path.read_bytes()


def collect(folder, fetch=False):
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError
    from io import BytesIO
    folder.mkdir(exist_ok=True,mode=0o700)
    with (folder/"documents.csv").open("w") as f:
        w=csv.writer(f)
        w.writerow("market code day finding check sha256 checked_utc source".split())
        for name,(url,expected,market,code,day,terms,finding) in DOCUMENTS.items():
            digest=""
            try:
                data=cached(folder/(name+".pdf"),url,fetch,7000000)
                digest=sha256(data).hexdigest()
                if not expected or digest!=expected:
                    status="review new bytes"
                else:
                    text=" ".join(" ".join(p.extract_text() for p in PdfReader(BytesIO(data)).pages).lower().split())
                    status="matched" if all(t in text for t in terms) else "review extraction"
            except (ValueError, OSError, PyPdfError, subprocess.SubprocessError):
                status="unavailable"
            w.writerow([market,code,day,finding if status=="matched" else "hold",status,digest,
                        datetime.now(timezone.utc).isoformat(),url])


def link(folder, queue):
    """Attach document findings to exact queue dates and scope closure notices by venue."""
    with (folder/"documents.csv").open() as f:
        docs=list(csv.DictReader(f))
    allowed={(m,c,d):(src,h,label) for src,h,m,c,d,_,label in DOCUMENTS.values()}
    seen=set()
    for doc in docs:
        key=doc["market"],doc["code"],doc["day"]
        if key not in allowed or key in seen:
            raise ValueError("Unexpected document identity")
        seen.add(key)
        url,digest,label=allowed[key]
        if doc["source"]!=url or (doc["check"]=="matched" and (
                not digest or doc["sha256"]!=digest or doc["finding"]!=label)):
            raise ValueError("Document evidence mismatch")
        if doc["check"]!="matched":
            doc["finding"]="hold"
    inputs = (checked_queue(queue,EVENTS),checked_queue(folder/"price_review.csv",PRICES))
    with (folder/"linked_evidence.csv").open("w") as f:
        w=csv.writer(f)
        w.writerow("market id code day trials finding check sha256 source".split())
        for rows in inputs:
            for row in rows:
                for doc in docs:
                    if (row["market"]!=doc["market"] or row["day"]!=doc["day"]
                            or doc["code"] not in (row["code"],"*")
                            or (doc["code"]=="*") != ("hits" in row)):
                        continue
                    w.writerow([row["market"],row["id"],row["code"],row["day"],
                                row.get("hits",row.get("trials")),doc["finding"],doc["check"],
                                doc["sha256"],doc["source"]])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--fetch",action="store_true")
    parser.add_argument("--queue",type=Path)
    args=parser.parse_args()
    collect(args.folder,args.fetch)
    if args.queue:
        link(args.folder,args.queue)
