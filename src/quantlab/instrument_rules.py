"""Screen US directory evidence. No inference of historical mandates from today's name."""
import re
import unicodedata

VERSION = "2026-12-22.1"
UNKNOWN = "unknown"
PRO = "https://www.proshares.com/our-etfs/"
# Code + directory ISIN + name checks restrict issuer evidence to reviewed identities.
# Multiples describe the objective at review, never realized leverage or past exposure.
REVIEW = {
    "SPY": ("US78462F1030", "State Street® SPDR® S&P 500® ETF Trust", "equity", 1, "https://www.ssga.com/us/en/institutional/etfs/state-street-spdr-sp-500-etf-trust-spy"),
    "VOO": ("US9229083632", "Vanguard S&P 500 ETF", "equity", 1, "https://advisors.vanguard.com/investments/products/voo/vanguard-sp-500-etf"),
    "IVV": ("US4642872000", "iShares Core S&P 500 ETF", "equity", 1, "https://www.ishares.com/us/products/239726/ISHARES-CORE-SP-500-ETF"),
    "QQQ": ("US46090E1038", "Invesco QQQ Trust", "equity", 1, "https://www.invesco.com/us/en/financial-products/etfs/invesco-qqq-trust-series-1.html"),
    "TQQQ": ("US74347X8314", "ProShares UltraPro QQQ", "equity", 3, PRO+"leveraged-and-inverse/tqqq"),
    "SQQQ": ("US74350P6759", "ProShares UltraPro Short QQQ", "equity", -3, PRO+"leveraged-and-inverse/SQQQ"),
    "UPRO": ("US74347X8645", "ProShares UltraPro S&P500", "equity", 3, PRO+"leveraged-and-inverse/UPRO"),
    "SVXY": ("US74347W1302", "ProShares Short VIX Short-Term Futures ETF", "volatility", -.5, PRO+"strategic/svxy"),
    "UVXY": ("US74347Y8396", "ProShares Ultra VIX Short-Term Futures ETF", "volatility", 1.5, PRO+"strategic/UVXY"),
    "KOLD": ("US74347Y8214", "ProShares UltraShort Bloomberg Natural Gas", "commodity", -2, PRO+"leveraged-and-inverse/KOLD"),
    "BOIL": ("US74347Y8701", "ProShares Ultra Bloomberg Natural Gas", "commodity", 2, PRO+"leveraged-and-inverse/BOIL"),
    "UGL": ("US74347W6012", "ProShares Ultra Gold", "commodity", 2, PRO+"leveraged-and-inverse/ugl"),
    "UCO": ("US74347W3209", "ProShares Ultra Bloomberg Crude Oil", "commodity", 2, PRO+"leveraged-and-inverse/uco"),
    "FNGO": ("US0636798565", "MicroSectors FANG+ Index 2X Leveraged ETN", "equity", 2, "https://microsectors.com/wp-content/uploads/fngo-fact-sheet.pdf"),
}

ASSETS = (
    ("multi_asset", r"multi[- ]asset|allocation|balanced fund|target date|stocks? and bonds?"),
    ("volatility", r"vix|vstoxx|volatility futures"),
    ("equity", r"miners?|mining|producers?|exploration|explorers|oil refiners|oil equipment|oil & gas exp|agribusiness|blockchain|oil services|energy infrastructure|equities"),
    ("crypto", r"bitcoin|ether(?:eum)?|crypto(?:currency)?|solana|xrp|digital assets?"),
    ("fixed_income", r"bonds?|treasur(?:y|ies)|t-bills?|municipal|muni|clo|mortgage[- ]backed|fixed income|floating rate|senior loans?|high yield corporate|tips"),
    ("commodity", r"commodit(?:y|ies)|gold|silver|platinum|palladium|natural gas|crude oil|brent oil|oil fund|db agriculture|base metals|precious metals|corn|wheat|sugar|soybean|gasoline|copper"),
    ("currency", r"currency|currencyshares|currencies|dollar (?:index|bullish|bearish)|yen|euro fx|swiss franc"),
    ("real_estate", r"reits?|real estate"),
    ("equity", r"equity|stocks?|health ?care|industrials|financials|technology|consumer (?:discretionary|staples)|utilities|aerospace|pharmaceuticals|broad market|emerging markets ex|dividend growth|total market|nasdaq 100|s&p (?:midcap|smallcap)|russell 1000|msci (?:usa|india|japan|china|europe|emerging markets)|ftse (?:developed|emerging markets)|s&p ?500|nasdaq[- ]?100|qqq|fang\+ index|russell (?:1000|2000|3000)|dow jones industrial|dow30|msci (?:eafe|acwi|world)|(?:small|mid|large|micro|mega)[ -]?cap|semiconductors?|biotech(?:nology)?|dividend aristocrats|msci|betabuilders|china a-shares|mlp|robotics|fintech|genomic|internet|adr"),
)
STRATEGIES = (
    ("options", r"covered call|buy[- ]write|putwrite|options?|premium income|collar(?:ed)?|yieldmax|weeklypay"),
    ("defined_outcome", r"buffer|defined (?:outcome|protection)|downside protection"),
    ("managed_futures", r"managed futures|trend following"),
    ("long_short", r"long[ /-]short|market neutral"),
    ("momentum", r"momentum"),
    ("low_volatility", r"(?:minimum|low|min) vol(?:atility)?"),
    ("dividend", r"dividend|dividends"),
    ("factor", r"value|growth|quality|factor|multifactor"),
    ("active", r"active|actively managed"),
    ("index_named", r"index|s&p|russell|msci|nasdaq|ftse"),
)


def _match(text, pattern):
    return re.search(r"\b(?:"+pattern+r")\b", text)


def classify(row):
    name = row["name"] or ""
    text = unicodedata.normalize("NFKC", name.replace("®", " ").replace("™", " ")).lower()
    text = re.sub("[−–—]", "-", text)
    evidence = {}

    def mark(field, value, clue, confidence="moderate"):
        evidence[field] = dict(value=value, evidence=clue, confidence=confidence)

    for field in ("product", "asset", "direction", "leverage", "strategy"):
        mark(field, UNKNOWN, None, "unknown")
    etn = _match(text, r"etns?|exchange[- ]traded notes?")
    etf = _match(text, r"etfs?|exchange[- ]traded funds?")
    if etn:
        mark("product", "etn", etn.group())
    elif etf:
        mark("product", "etf", etf.group())
    else:
        mark("product", "etf_candidate", "provider ETF category only", "low")
    for field, patterns in [("asset", ASSETS), ("strategy", STRATEGIES)]:
        for value, pattern in patterns:
            match = _match(text, pattern)
            if match:
                mark(field, value, match.group())
                break

    if "first trust natural gas etf" in text:
        mark("asset", UNKNOWN, "Gas industry versus underlying commodity unclear", "unknown")

    multiple = re.search(r"(?<![\w.])([+-]?\d+(?:\.\d+)?)\s*x\b", text)
    inverse = _match(text, r"inverse|proshares ultrashort|bear|double short|short (?:vix|qqq|s&p|dow|russell)|ultrapro short|\d+x (?:\w+ )?short|proshares short(?![- ]term)")
    geared = _match(text, r"leveraged|double (?:short|long)|proshares ultra(?:pro|short)?")
    long = _match(text, r"bull|double long|\d+x long|\d+x \w+ long")
    target = None
    if multiple:
        magnitude = float(multiple.group(1))
        if magnitude < 0 or inverse:
            mark("direction", "inverse", multiple.group() if magnitude < 0 else inverse.group())
        elif long:
            mark("direction", "long", long.group())
        if magnitude:
            mark("leverage", "amplified" if abs(magnitude)>1 else
                 "unit" if abs(magnitude)==1 else "fractional", multiple.group())
    elif geared:
        mark("leverage", "amplified_signal", geared.group())
    if inverse:
        mark("direction", "inverse", inverse.group())
    elif long and evidence["direction"]["value"] == UNKNOWN:
        mark("direction", "long", long.group())
    if evidence["strategy"]["value"] == UNKNOWN and _match(text, "daily") and (multiple or inverse):
        mark("strategy", "daily_target_signal", "daily with gearing or inverse language")
    issuer = REVIEW.get(row["code"])
    status = "unreviewed"
    if issuer:
        isin, expected_name, asset, objective, url = issuer
        status = "identity_mismatch"
        if (row["isin"] == isin and expected_name == name and row["population"] == "active"
                and row["identities"] == 1 and row["currency"] == "USD"):
            status = "issuer_review"
            target = objective
            mark("product", "etn" if row["code"]=="FNGO" else "etf", url, "high")
            mark("asset", asset, url, "high")
            mark("direction", "inverse" if target<0 else "long", url, "high")
            mark("leverage", "amplified" if abs(target)>1 else
                 "unit" if abs(target)==1 else "fractional", url, "high")
            mark("strategy", "index_tracking" if target==1 else "daily_target", url, "high")
    return dict(**{key: value["value"] for key, value in evidence.items()},
                objective=target, review=status, evidence=evidence)
