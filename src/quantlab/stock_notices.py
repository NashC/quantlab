"""S&P 500 quarterly rebalance notices for 2023 through 2025.

Only the S&P 500 rows from the linked S&P DJI quarterly releases are
transcribed, in table order. Additions and deletions are independent sets,
not matched pairs. Effective dates are exchange sessions at the open.
Symbols are as announced. These are neither continuous membership records
nor evidence of delistings. No off-cycle announcements enter this sample.
"""


def _notice(slug: str, added: list[str], removed: list[str]) -> dict:
    return dict(announced=slug[:10], source="https://press.spglobal.com/" + slug,
                added=added, removed=removed, verified=True)


NOTICES = {
    "2023-03-20": _notice(
        "2023-03-03-Fair-Isaac-Co-Set-to-Join-S-P-500-"
        "Others-to-Join-S-P-MidCap-400-and-S-P-SmallCap-600",
        ["FICO"], ["LUMN"],
    ),
    # The release table prints June 19. Its lead explicitly specifies June 20
    # because June 19 was a market holiday.
    "2023-06-20": _notice(
        "2023-06-02-Palo-Alto-Networks-Set-to-S-P-500-"
        "Others-to-Join-S-P-MidCap-400-and-S-P-SmallCap-600",
        ["PANW"], ["DISH"],
    ),
    "2023-09-18": _notice(
        "2023-09-01-Blackstone-and-Airbnb-Set-to-Join-S-P-500-"
        "Others-to-Join-S-P-100%2C-S-P-MidCap-400-and-S-P-SmallCap-600",
        ["BX", "ABNB"], ["LNC", "NWL"],
    ),
    "2023-12-18": _notice(
        "2023-12-01-Uber-Technologies%2C-Jabil-and-Builders-FirstSource-Set-to-Join-S-P-500-"
        "Others-to-Join-S-P-MidCap-400-and-S-P-SmallCap-600",
        ["UBER", "JBL", "BLDR"], ["SEE", "ALK", "SEDG"],
    ),
    "2024-03-18": _notice(
        "2024-03-01-Super-Micro-Computer-and-Deckers-Outdoor-Set-to-Join-S-P-500-"
        "Others-to-Join-S-P-100%2C-S-P-MidCap-400-and-S-P-SmallCap-600",
        ["SMCI", "DECK"], ["WHR", "ZION"],
    ),
    "2024-06-24": _notice(
        "2024-06-07-KKR%2C-CrowdStrike-Holdings-and-GoDaddy-Set-to-Join-S-P-500-"
        "Others-to-Join-S-P-MidCap-400-and-S-P-SmallCap-600",
        ["KKR", "CRWD", "GDDY"], ["RHI", "CMA", "ILMN"],
    ),
    "2024-09-23": _notice(
        "2024-09-06-Palantir-Technologies%2C-Dell-Technologies%2C-and-Erie-Indemnity-Set-to-Join-S-P-500-"
        "Others-to-Join-S-P-MidCap-400-and-S-P-SmallCap-600",
        ["PLTR", "DELL", "ERIE"], ["AAL", "ETSY", "BIO"],
    ),
    "2024-12-23": _notice(
        "2024-12-06-Apollo-Global-Management-and-Workday-Set-to-Join-S-P-500-"
        "Others-to-Join-S-P-MidCap-400-and-S-P-SmallCap-600",
        ["APO", "WDAY"], ["QRVO", "AMTM"],
    ),
    "2025-03-24": _notice(
        "2025-03-07-DoorDash%2C-TKO-Group-Holdings%2C-Williams-Sonoma-and-Expand-Energy-Set-to-Join-S-P-500-"
        "Others-to-Join-S-P-100%2C-S-P-MidCap-400-and-S-P-SmallCap-600",
        ["DASH", "TKO", "WSM", "EXE"], ["BWA", "TFX", "CE", "FMC"],
    ),
    # No primary release verified. An empty list here does not assert zero changes.
    "2025-06-23": dict(announced=None, source=None, added=[], removed=[], verified=False),
    "2025-09-22": _notice(
        "2025-09-05-AppLovin%2C-Robinhood-Markets-and-Emcor-Group-Set-to-Join-S-P-500-"
        "Others-to-Join-S-P-100%2C-S-P-MidCap-400-and-S-P-SmallCap-600",
        ["APP", "HOOD", "EME"], ["MKTX", "CZR", "ENPH"],
    ),
    "2025-12-22": _notice(
        "2025-12-05-CRH%2C-Carvana-and-Comfort-Systems-USA-Set-to-Join-S-P-500-"
        "Others-to-Join-S-P-MidCap-400-and-S-P-SmallCap-600",
        ["CRH", "CVNA", "FIX"], ["LKQ", "SOLS", "MHK"],
    ),
}
