"""Dated S&P 500 changes, separate from the frozen quarterly cohort.

Each extra release is identified by its S&P Global press URL suffix.
The S&P 500 table supplies effective date, symbol, and addition flag.
Off-cycle refers to the announcement, even when effective on rebalance day.
Index deletions do not prove a delisting, settlement price or permanent ID.
"""

from datetime import date

from quantlab.stock_notices import NOTICES


_OFF_CYCLE = (
    ("2022-12-28-GE-HealthCare-Technologies-Set-to-Join-S-P-500-"
     "Vornado-Realty-Trust-to-Join-S-P-MidCap-400-RXO-to-Join-S-P-SmallCap-600",
     (("2023-01-04", "GEHC", True),
      ("2023-01-05", "VNO", False))),
    ("2023-03-10-Insulet-Set-to-Join-S-P-500",
     (("2023-03-15", "PODD", True),
      ("2023-03-15", "SIVB", False))),
    ("2023-03-13-Bunge-Set-to-Join-S-P-500",
     (("2023-03-15", "BG", True),
      ("2023-03-15", "SBNY", False))),
    ("2023-05-01-Axon-Enterprise-Set-to-Join-S-P-500-"
     "STAG-Industrial-to-Join-S-P-MidCap-400",
     (("2023-05-04", "AXON", True),
      ("2023-05-04", "FRC", False))),
    ("2023-08-21-Kenvue-Set-to-Join-S-P-500-"
     "Advance-Auto-Parts-to-Join-S-P-SmallCap-600",
     (("2023-08-25", "KVUE", True),
      ("2023-08-25", "AAP", False))),
    ("2023-09-28-Veralto-Set-to-Join-S-P-500-"
     "Vestis-to-Join-S-P-MidCap-400-Others-to-Join-S-P-SmallCap-600",
     (("2023-10-02", "VLTO", True),
      ("2023-10-03", "DXC", False))),
    ("2023-10-13-Lululemon-Athletica-Hubbell-Set-to-Join-S-P-500-"
     "Others-to-Join-S-P-MidCap-400-and-S-P-SmallCap-600",
     (("2023-10-18", "LULU", True),
      ("2023-10-18", "HUBB", True),
      ("2023-10-18", "ATVI", False),
      ("2023-10-18", "OGN", False))),
    ("2024-03-27-GE-Vernova-and-Solventum-Set-to-Join-S-P-500-"
     "Dentsply-Sirona-to-Join-S-P-MidCap-400-Others-to-Join-S-P-SmallCap-600",
     (("2024-04-01", "SOLV", True),
      ("2024-04-02", "GEV", True),
      ("2024-04-03", "VFC", False),
      ("2024-04-03", "XRAY", False))),
    ("2024-05-03-Vistra-Set-to-Join-S-P-500-"
     "Aaon-to-Join-S-P-MidCap-400-Marathon-Digital-Holdings-to-Join-S-P-SmallCap-600",
     (("2024-05-08", "VST", True),
      ("2024-05-08", "PXD", False))),
    ("2024-09-24-Amentum-Set-to-Join-S-P-500-"
     "Bath-Body-Works-to-Join-S-P-SmallCap-600",
     (("2024-09-30", "AMTM", True),
      ("2024-10-01", "BBWI", False))),
    ("2024-11-21-Texas-Pacific-Land-Set-to-Join-S-P-500%2C-"
     "Mueller-Industries-to-Join-S-P-MidCap-400-and-Atlas-Energy-Solutions-to-Join-S-P-SmallCap-600",
     (("2024-11-26", "TPL", True),
      ("2024-11-26", "MRO", False))),
    ("2024-12-18-Lennox-International-Set-to-Join-S-P-500-"
     "and-BILL-Holdings-to-Join-S-P-MidCap-400",
     (("2024-12-23", "LII", True),
      ("2024-12-23", "CTLT", False))),
    ("2025-05-12-Coinbase-Global-Set-to-Join-S-P-500",
     (("2025-05-19", "COIN", True),
      ("2025-05-19", "DFS", False))),
    ("2025-07-02-Datadog-Set-to-Join-S-P-500",
     (("2025-07-09", "DDOG", True),
      ("2025-07-09", "JNPR", False))),
    ("2025-07-14-The-Trade-Desk-Set-to-Join-S-P-500",
     (("2025-07-18", "TTD", True),
      ("2025-07-18", "ANSS", False))),
    ("2025-07-18-Block-Set-to-Join-S-P-500",
     (("2025-07-23", "XYZ", True),
      ("2025-07-23", "HES", False))),
    ("2025-08-25-Interactive-Brokers-Group-Set-to-Join-S-P-500%2C-"
     "Talen-Energy-to-Join-S-P-MidCap-400-and-Kinetik-Holdings-to-Join-S-P-SmallCap-600",
     (("2025-08-28", "IBKR", True),
      ("2025-08-28", "WBA", False))),
    ("2025-10-27-Solstice-Advance-Materials-and-Qnity-Electronics-Set-to-Join-S-P-500-"
     "Others-to-Join-S-P-SmallCap-600",
     (("2025-10-30", "SOLS", True),
      ("2025-10-31", "KMX", False),
      ("2025-11-03", "Q", True),
      ("2025-11-04", "EMN", False))),
    ("2025-11-24-Sandisk-Set-to-Join-S-P-500-"
     "Upwork%2C-First-Interstate-BancSystem%2C-PTC-Therapeutics-to-Join-S-P-SmallCap-600",
     (("2025-11-28", "SNDK", True),
      ("2025-11-28", "IPG", False))),
    ("2025-12-08-Ares-Management-Set-to-Join-S-P-500-"
     "Sezzle-and-Vital-Farms-to-Join-S-P-SmallCap-600",
     (("2025-12-11", "ARES", True),
      ("2025-12-11", "K", False))),
)


def _changes():
    for slug, changes in _OFF_CYCLE:
        for effective, symbol, added in changes:
            yield dict(effective=effective, symbol=symbol, added=added, kind="off_cycle",
                       announced=slug[:10], source="https://press.spglobal.com/" + slug)
    for effective, notice in NOTICES.items():
        if notice["verified"]:
            for field in ("added", "removed"):
                for symbol in notice[field]:
                    yield dict(effective=effective, symbol=symbol, added=field == "added",
                               kind="quarterly", announced=notice["announced"], source=notice["source"])


def membership_events(as_of: str, *, symbol: str | None = None) -> dict:
    """Return changes effective through the given ISO day, never a constituent list.

    A notice is visible only after its publication day, to avoid using an
    after-close announcement at that close. Never forward-fill a missing event.
    """
    if (type(as_of) is not str or date.fromisoformat(as_of).isoformat() != as_of
            or not "2023-01-01" <= as_of <= "2025-12-31"):
        raise ValueError("Expected ISO day within 2023–2025")
    if symbol is not None and (type(symbol) is not str or not symbol.isascii()
                               or not symbol.isalpha() or not symbol.isupper()):
        raise ValueError("Expected uppercase symbol")
    events = sorted((row for row in _changes()
                     if row["announced"] < as_of and row["effective"] <= as_of
                     and (symbol is None or row["symbol"] == symbol)),
                    key=lambda r: (r["effective"], r["symbol"]))
    if len({(r["symbol"],r["effective"]) for r in events}) != len(events):
        raise ValueError("Conflicting changes on one effective date")
    return dict(as_of=as_of, symbol=symbol, events=events, complete=False,
                gaps=dict(opening_roster="unknown", off_cycle_completeness="unknown",
                          unverified_quarters=[day for day, row in NOTICES.items()
                                               if day <= as_of and not row["verified"]]))
