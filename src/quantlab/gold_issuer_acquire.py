"""Cache public issuer distributions by venue, then replay without a network."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from html import unescape
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess

JOBS = {
    "US-IVE": ("US4642874089", "https://www.ishares.com/us/products/239728/ishares-s-p-500-value-etf"),
    "US-SLVP": ("US4642863272", "https://www.ishares.com/us/products/239656/ishares-msci-global-silver-and-metals-miners-etf"),
    "US-IEFA": ("US46432F8427", "https://www.ishares.com/us/products/244049/ishares-core-msci-eafe-etf"),
    "US-EEMA": ("US4642864262", "https://www.ishares.com/us/products/239629/ishares-msci-emerging-markets-asia-etf"),
    "US-EMIF": ("US4642882165", "https://www.ishares.com/us/products/239735/ishares-emerging-markets-infrastructure-etf"),
    "TO-CEW": ("CA46433J1084", "https://www.blackrock.com/ca/investors/en/products/239532/ishares-equal-weight-banc-lifeco-etf"),
    "TO-XDIV": ("CA46435V1094", "https://www.blackrock.com/ca/investors/en/products/287823/ishares-core-msci-canadian-quality-dividend-index-etf"),
    "TO-CPD": ("CA46431G2053", "https://www.blackrock.com/ca/investors/en/products/239836/ishares-sptsx-canadian-preferred-share-index-fund"),
    "TO-XEI": ("CA46431L1132", "https://www.blackrock.com/ca/investors/en/products/239846/ishares-sptsx-equity-income-index-etf"),
    "TO-XEH": ("CA46434X1069", "https://www.blackrock.com/ca/investors/en/products/262832/ishares-msci-europe-imi-index-etf-cadhedged-fund"),
    "US-EWM": ("US46434G8143", "https://www.ishares.com/us/products/239669/ishares-msci-malaysia-etf"),
    "US-EWN": ("US4642868149", "https://www.ishares.com/us/products/239671/ishares-msci-netherlands-etf"),
    "US-DVYE": ("US4642863199", "https://www.ishares.com/us/products/239526/ishares-emerging-markets-dividend-etf"),
    "US-IJJ": ("US4642877058", "https://www.ishares.com/us/products/239764/ishares-s-p-mid-cap-400-value-etf"),
    "TO-CYH": ("CA46433E1097", "https://www.blackrock.com/ca/investors/en/products/239556/ishares-global-monthly-dividend-index-etf"),
    "TO-XLB": ("CA46430M1041", "https://www.blackrock.com/ca/investors/en/products/239489/ishares-canadian-long-term-bond-index-etf"),
    "TO-CIF": ("CA46433R1001", "https://www.blackrock.com/ca/investors/en/products/239554/ishares-global-infrastructure-index-fund"),
    "TO-CDZ": ("CA46433F1062", "https://www.blackrock.com/ca/investors/en/products/239834/ishares-sptsx-canadian-dividend-aristocrats-index-fund"),
    "US-IGF": ("US4642883726", "https://www.ishares.com/us/products/239746/ishares-global-infrastructure-etf"),
    "US-ENZL": ("US4642891232", "https://www.ishares.com/us/products/239672/ishares-msci-new-zealand-etf"),
    "US-EIDO": ("US46429B3096", "https://www.ishares.com/us/products/239661/ishares-msci-indonesia-etf"),
    "US-EWK": ("US4642863017", "https://www.ishares.com/us/products/239610/ishares-msci-belgium-etf"),
    "TO-CGR": ("CA46433A2065", "https://www.blackrock.com/ca/investors/en/products/239558/ishares-global-real-estate-index-fund"),
    "TO-XPF": ("CA46431J1003", "https://www.blackrock.com/ca/investors/en/products/239851/ishares-sptsx-north-american-preferred-stock-index-etf-cadhedged-fund"),
    "TO-COW": ("CA46433W1095", "https://www.blackrock.com/ca/investors/en/products/239548/ishares-global-agriculture-index-fund"),
    "TO-XMI": ("CA46433U1030", "https://www.blackrock.com/ca/investors/en/products/239625/ishares-msci-eafe-minimum-volatility-index-etf"),
    "US-IXUS": ("US46432F8344", "https://www.ishares.com/us/products/244048/ishares-core-msci-total-international-stock-etf"),
    "US-EWA": ("US4642861037", "https://www.ishares.com/us/products/239607/ishares-msci-australia-etf"),
    "US-EWD": ("US4642867562", "https://www.ishares.com/us/products/239684/ishares-msci-sweden-etf"),
    "US-EWH": ("US4642868719", "https://www.ishares.com/us/products/239657/ishares-msci-hong-kong-etf"),
    "TO-XGD": ("CA46428M1086", "https://www.blackrock.com/ca/investors/en/products/239848/ishares-sptsx-global-gold-index-etf"),
    "TO-XHC": ("CA46431R1029", "https://www.blackrock.com/ca/investors/en/products/239743/ishares-global-healthcare-index-etf-cadhedged-fund"),
    "TO-XRB": ("CA46431C1059", "https://www.blackrock.com/ca/investors/en/products/239490/ishares-canadian-real-return-bond-index-etf"),
    "TO-XUT": ("CA46431M1032", "https://www.blackrock.com/ca/investors/en/products/239844/ishares-sptsx-capped-utilities-index-etf"),
    "US-AAXJ": ("US4642881829", "https://www.ishares.com/us/products/239601/ishares-msci-all-country-asia-ex-japan-etf"),
    "US-EFV": ("US4642888774", "https://www.ishares.com/us/products/239628/ishares-msci-eafe-value-etf"),
    "US-USRT": ("US4642885218", "https://www.ishares.com/us/products/239544/ishares-core-u-s-reit-etf"),
    "US-IEMG": ("US46434G1031", "https://www.ishares.com/us/products/244050/ishares-core-msci-emerging-markets-etf"),
    "TO-XIU": ("CA46428D1087", "https://www.blackrock.com/ca/investors/en/products/239832/ishares-sptsx-60-index-etf"),
    "TO-XFN": ("CA46431B1076", "https://www.blackrock.com/ca/investors/en/products/239840/ishares-sptsx-capped-financials-index-etf"),
    "TO-XTR": ("CA46431F1080", "https://www.blackrock.com/ca/investors/en/products/239495/ishares-diversified-monthly-income-etf"),
    "TO-XFH": ("CA46435E1079", "https://www.blackrock.com/ca/investors/en/products/272102/ishares-core-msci-eafe-imi-index"),
    "US-IYR": ("US4642877397", "https://www.ishares.com/us/products/239520/ishares-u-s-real-estate-etf"),
    "US-ILF": ("US4642873909", "https://www.ishares.com/us/products/239761/ishares-latin-america-40-etf"),
    "US-MXI": ("US4642886950", "https://www.ishares.com/us/products/239748/ishares-global-materials-etf"),
    "US-ACWX": ("US4642882405", "https://www.ishares.com/us/products/239594/ishares-msci-acwi-ex-u-s-etf"),
    "US-EPOL": ("US46429B6065", "https://www.ishares.com/us/products/239676/ishares-msci-poland-etf"),
    "US-EPP": ("US4642866655", "https://www.ishares.com/us/products/239674/ishares-msci-pacific-ex-japan-etf"),
    "US-EUFN": ("US4642891802", "https://www.ishares.com/us/products/239645/ishares-msci-europe-financials-etf"),
    "US-EWL": ("US4642867497", "https://www.ishares.com/us/products/239685/ishares-msci-switzerland-etf"),
    "TO-XHY": ("CA46430D1042", "https://www.blackrock.com/ca/investors/en/products/239858/ishares-us-high-yield-bond-index-etf-cadhedged-fund"),
    "TO-XEC": ("CA46434U1021", "https://www.blackrock.com/ca/investors/en/products/251423/ishares-msci-emerging-markets-imi-index-etf"),
    "TO-XSP": ("CA46428J1057", "https://www.blackrock.com/ca/investors/en/products/239727/ishares-sp-500-index-etf-cadhedged-fund"),
    "TO-XWD": ("CA46430Y1088", "https://www.blackrock.com/ca/investors/en/products/239697/ishares-msci-world-index-etf"),
    "TO-XIC": ("CA46430J1012", "https://www.blackrock.com/ca/investors/en/products/239837/ishares-sptsx-capped-composite-index-etf"),
    "TO-XMA": ("CA46431E1016", "https://www.blackrock.com/ca/investors/en/products/239842/ishares-sptsx-capped-materials-index-etf"),
    "TO-XMD": ("CA46430H1055", "https://www.blackrock.com/ca/investors/en/products/239845/ishares-sptsx-completion-index-etf"),
    "TO-XEF": ("CA46434T1057", "https://www.blackrock.com/ca/investors/en/products/251421/ishares-msci-eafe-imi-index-etf"),
    "XETRA-EXV1": ("DE000A0F5UJ7", "https://www.ishares.com/de/privatanleger/de/produkte/251934/ishares-stoxx-europe-600-banks-ucits-etf_44"),
    "XETRA-EXSB": ("DE0002635273", "https://www.ishares.com/de/privatanleger/de/produkte/251763/EXSB"),
    "XETRA-EXSA": ("DE0002635307", "https://www.ishares.com/de/privatanleger/de/produkte/251931/"),
    "XETRA-EXXW": ("DE000A0H0744", "https://www.ishares.com/de/privatanleger/de/produkte/251764"),
    "LSE-SLXX": ("IE00B00FV011", "https://www.ishares.com/uk/individual/en/products/251839/SLXX"),
    "LSE-EMBE": ("IE00B9M6RS56", "https://www.ishares.com/ch/individual/en/products/254531/ishares-j-p-morgan-em-bond-eur-hedged-ucits-etf"),
    "TO-XAW": ("CA46435D1096", "https://www.blackrock.com/ca/investors/en/products/272108/ishares-core-sp-us-total-market-index"),
    "TO-XCS": ("CA46428G2009", "https://www.blackrock.com/ca/investors/en/products/239852/ishares-sptsx-small-cap-index-etf"),
    "TO-XDV": ("CA46430W1023", "https://www.blackrock.com/ca/investors/en/products/239496/ishares-canadian-select-dividend-index-etf"),
    "TO-XEG": ("CA46428C1005", "https://www.blackrock.com/ca/investors/en/products/239839/ishares-sptsx-capped-energy-index-etf"),
    "TO-XEM": ("CA46430E1025", "https://www.blackrock.com/ca/investors/en/products/239636/ishares-msci-emerging-markets-index-etf"),
    "TO-XRE": ("CA46431D1033", "https://www.blackrock.com/ca/investors/en/products/239843/ishares-sptsx-capped-reit-index-etf"),
    "TO-XIN": ("CA46428L1004", "https://www.blackrock.com/ca/investors/en/products/239624/ishares-msci-eafe-index-etf-cadhedged-fund"),
    "US-IEV": ("US4642878619", "https://www.ishares.com/us/products/239736/ishares-europe-etf"),
    "US-JXI": ("US4642887115", "https://www.ishares.com/us/products/239753/ishares-global-utilities-etf"),
    "US-IDV": ("US4642884484", "https://www.ishares.com/us/products/239499/ishares-international-select-dividend-et"),
    "US-EWU": ("US46435G3341", "https://www.ishares.com/us/products/239690/ishares-msci-united-kingdom-etf"),
    "LSE-INXG": ("IE00B1FZSD53", "https://www.ishares.com/uk/individual/en/products/251717/ishares-index-linked-gilts-ucits-etf"),
    "XETRA-ISPA": ("DE000A0F5UH1", "https://www.ishares.com/de/privatanleger/de/produkte/251973/ishares-stoxx-global-select-dividend-100-ucits-etf-de-ispa"),
    "XETRA-EXW1": ("DE0005933956", "https://www.ishares.com/de/privatanleger/de/produkte/251783/"),
    "XETRA-EXV6": ("DE000A0F5UK5", "https://www.ishares.com/de/privatanleger/de/produkte/251936/ishares-stoxx-europe-600-basic-resources-ucits-etf-de-exv6"),
    "TO-TD1": ("CA8911605092", "https://www.td.com/content/dam/tdcom/canada/about-td/for-investors/investor-relations/share-information/share-price-dividend-history/dividend-history.pdf"),
    "TO-FTS2": ("CA3495531079", "https://www.fortisinc.com/docs/default-source/investor-centre/historical-dividends-1972-2019_updated-jan-2020.pdf"),
}
UNITS = {"US": "USD", "XETRA": "EUR", "LSE": "GBP", "TO": "CAD"}
PDF_HASH = {
    "TD": "3c2bc6155c8915c70c277bde7d208211c797039f0370cbf201fb3906fdb54959",
    "FTS": "ab78220dd467eab302835d992e47f27722bcf3eb94c9ddbbc19edc2327a165bd",
}


def identity(name):
    market, code = name.split("-")
    return market, {"FTS2":"FTS", "TD1":"TD"}.get(code, code), JOBS[name][0], "EUR" if name == "LSE-EMBE" else UNITS[market]


def page_identity(text, code, identifier):
    title = re.search(r"<title>(.*?)</title>", text, re.S)
    parts = title[1].split("|") if title else []
    if len(parts) < 2 or parts[1].strip() != code or not re.search(r"\b"+identifier+r"\b", text):
        raise ValueError("Wrong share class")


def session(value):
    # strptime accepts missing leading zeroes, which can silently move an ex-date.
    if not re.fullmatch(r"[0-9]{8}", str(value)):
        raise ValueError("Invalid ex-date")
    return date.fromisoformat(str(value))


def unique_fields(items):
    data = dict(items)
    if len(data) != len(items):
        raise ValueError("Duplicate source field")
    return data


def fund(raw, code, isin, unit):
    text = unescape(raw.decode("utf-8"))
    page_identity(text, code, isin)
    starts = list(re.finditer(r'\{"exDate":\{"name":"exDate"', text))
    if len(starts) != 1:
        raise ValueError("Missing or ambiguous distribution table")
    table = json.JSONDecoder(parse_float=Decimal, object_pairs_hook=unique_fields).raw_decode(text[starts[0].start():])[0]
    amounts = table["totalDistribution"]
    if amounts["fullName"] != "performance.distributions.table.totalDistribution":
        raise ValueError("Unexpected distribution field")
    for d, v, prefix in zip(table["exDate"]["value"], amounts["value"], amounts["prefix"], strict=True):
        if prefix.strip() != ("$" if unit == "USD" else unit):
            raise ValueError("Distribution currency mismatch")
        yield session(d), Decimal(str(v))


def bank(raw, code):
    from pypdf import PdfReader
    if sha256(raw).hexdigest() != PDF_HASH[code]:
        raise ValueError("Changed PDF needs layout review")
    pages = PdfReader(BytesIO(raw)).pages
    text = "\n".join(page.extract_text() for page in pages[:2])
    if "Ex-Dividend Date" not in text:
        raise ValueError("No ex-date column")
    if code == "TD":
        stamp = r"[A-Z][a-z]{2}\. \d{2}, \d{4}"
        for d, v in re.findall(fr"{stamp} ({stamp}) {stamp} {stamp} (\d+\.\d+) \$", text):
            yield datetime.strptime(d, "%b. %d, %Y").date(), Decimal(v)
    else:
        year = None
        for line in text.splitlines():
            m = re.match(r"(?:(\d{4}) )?\w{3} \d{1,2} (?:\(\d{4}\) )?(\w{3} \d{1,2}) \w{3} \d{1,2} \w{3} \d{1,2} (\d+\.\d+)\$", line)
            if m:
                year = m[1] or year
                yield datetime.strptime(f"{year} {m[2]}", "%Y %b %d").date(), Decimal(m[3])


def canadian(page, table, code, isin):
    text = page.decode("utf-8")
    page_identity(text, code, isin[2:-1])
    cols = re.search(r'<table[^>]+id="allDistroTable".*?</table>', text, re.S)
    if not cols or re.findall(r'<th class="col(\w+) ', cols[0]) != [
            "ExDate", "PayableDate", "RecordDate", "CashDistribution", "TotalDistribution", "ReinvestedDistribution"]:
        raise ValueError("Unexpected cash column order")
    for ex, _, _, cash, total, other in json.loads(table.decode("utf-8-sig"), parse_float=Decimal, object_pairs_hook=unique_fields)["all.table"]["aaData"]:
        if not all(v["display"].startswith("CAD ") for v in (cash,total,other)):
            raise ValueError("Unexpected Canadian currency")
        if any(not Decimal(v["raw"]).is_finite() or Decimal(v["raw"]) < 0 for v in (cash, total, other)):
            raise ValueError("Invalid Canadian distribution")
        if abs(Decimal(cash["raw"])+Decimal(other["raw"])-Decimal(total["raw"])) > Decimal(".00001"):
            raise ValueError("Reinvestment does not reconcile")
        yield session(ex["raw"]), Decimal(cash["raw"])


def extract(name, raw, table=None):
    market, code, isin, unit = identity(name)
    if code in PDF_HASH:
        values = bank(raw, code)
    elif market == "TO":
        values = canadian(raw, table, code, isin)
    else:
        values = fund(raw, code, isin, unit)
    result = {}
    for day, value in values:
        if not date(2009,12,1) <= day <= date(2020,12,31):
            continue
        if day in result or not value.is_finite() or value < 0:
            raise ValueError("Duplicate or invalid payment")
        result[day] = value
    if code in PDF_HASH:
        for year in range(2010, 2021 if code == "TD" else 2020):
            if sum(d.year == year for d in result) != 4:
                raise ValueError("Incomplete bank dividend year")
    if not any(result.values()):
        raise ValueError("No positive historical distributions")
    return result


def retrieve(cache, name, fetch, url=None):
    url = url or JOBS[name][1]
    path, receipt = cache/name, cache/(name+".json")
    if path.is_symlink() or receipt.is_symlink():
        raise ValueError("Unexpected link")
    if not path.exists() and not receipt.exists() and fetch:
        started = datetime.now(timezone.utc).isoformat()
        response = subprocess.check_output(["curl", "-q", "-fsS", "--proto", "=https",
            "--max-time", "35", "--max-filesize", "20000000", "-w", "%{http_code}", url], timeout=40)
        if response[-3:] != b"200":
            raise ValueError("Unexpected HTTP status")
        raw = response[:-3]
        meta = dict(url=url, sha256=sha256(raw).hexdigest(), started=started,
                    received=datetime.now(timezone.utc).isoformat())
        with path.open("xb") as f:
            f.write(raw)
        with receipt.open("x") as f:
            json.dump(meta, f)
    if not path.is_file() or not receipt.is_file() or not 0 < path.stat().st_size <= 20000000:
        raise ValueError("Unexpected response size")
    raw = path.read_bytes()
    meta = json.loads(receipt.read_text(), object_pairs_hook=unique_fields)
    if meta["url"] != url or meta["sha256"] != sha256(raw).hexdigest():
        raise ValueError("Changed response or source")
    start, end = (datetime.fromisoformat(meta[k]) for k in ("started", "received"))
    if not start.tzinfo or not end.tzinfo or start > end:
        raise ValueError("Invalid receipt timestamps")
    return raw, meta


def collect(cache, registry, out, fetch=False):
    cache.mkdir(mode=0o700, exist_ok=True)
    out.mkdir(mode=0o700, exist_ok=False)
    def market_jobs(market):
        results = {}
        for name in JOBS:
            if identity(name)[0] != market:
                continue
            try:
                cache_key = name if name != "TO-XDV" else "TO-XDV-239496"
                raw, meta = retrieve(cache, cache_key, fetch, JOBS[name][1])
                table = None
                if market == "TO" and identity(name)[1] not in PDF_HASH:
                    page_identity(unescape(raw.decode()), identity(name)[1], JOBS[name][0][2:-1])
                    uri, = re.findall(r'id="distroAllTable"[^>]*data-ajaxuri="([^"]+)"', raw.decode())
                    if not re.fullmatch(r"/ca/investors/en/products/[0-9]+/[a-z0-9-]+/[0-9]+\.ajax\?tab=distributions&fileType=json&subtab=all.table", uri):
                        raise ValueError("Unrecognized distribution link")
                    if uri.split("/")[5] != JOBS[name][1].split("/")[7]:
                        raise ValueError("Wrong fund distribution link")
                    table, meta["table"] = retrieve(cache, cache_key+"-table", fetch, "https://www.blackrock.com"+uri)
                payments = extract(name, raw, table)
                results[name] = (meta, payments)
            except (OSError, ValueError, InvalidOperation, KeyError, IndexError, TypeError, AttributeError, subprocess.SubprocessError) as exc:
                results[name] = (dict(hold=str(exc), url=JOBS[name][1]), {})
        return results
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = {k:v for group in pool.map(market_jobs, UNITS) for k,v in group.items()}
    with registry.open(newline="") as f:
        reader = csv.DictReader(f)
        base = list(reader)
    with (out/"registry.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=reader.fieldnames)
        w.writeheader()
        w.writerows(base)
        for name, (meta, payments) in results.items():
            for day, amount in sorted(payments.items()):
                if amount:
                    w.writerow(dict(zip(reader.fieldnames, (*identity(name), day, amount, "declared", meta["url"]), strict=True)))
    summary = {k: dict(**v, distributions=sum(x>0 for x in payments.values())) for k,(v,payments) in results.items()}
    (out/"sources.json").write_text(json.dumps(summary, indent=2))
    for k, v in summary.items():
        print(k, v.get("hold",v["distributions"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for field in ("cache", "registry", "out"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--fetch", action="store_true")
    collect(**vars(parser.parse_args()))
