"""Liquidity capacity only. A complete-path sample can never authorize a trade."""
from decimal import Decimal, localcontext
from quantlab import explore_studies, explore_variants, pilot_projection, stock_archive_screen
from quantlab.historian import require

PACKET = "adad062c59028c62b9ed6d2393836f02b2c1cb2a6acb7bc13785bd8bfe6ccbe8"


def prepare(db, root):
    """Called offline inside a read transaction on the verified default archive."""
    from quantlab import stock_archive_actions, stock_universe_pilot
    screen = stock_archive_screen
    days = screen.sessions()
    screen._pin(db, screen.world_quality.read_snapshot(screen.dates.DEFAULT_QUALITY)["report"])
    screen._prepare(db, days)
    stock_archive_actions.classify(db)
    data = stock_universe_pilot.build(db, days)
    folder = explore_variants._folder(root / "stock-sample", create=True)
    return explore_studies._put(folder, data)


def preview(root, settings):
    folder = root / "stock-sample"
    if not (folder / (PACKET + ".json")).exists():
        raise ValueError("Prepare the verified stock sample on this Studio host first")
    data = explore_studies._get(explore_variants._folder(folder), PACKET)
    days, members = data["days"], data["members"]
    require(data["research_authorized"] is False and data["lineage"] == pilot_projection.LINEAGE
            and days == stock_archive_screen.sessions() and len(members) == len(set(members)) == 100
            and set(members) == set(data["dollars"]), "Wrong stock sample")
    lookback, interval = settings["lookback"], settings["interval"]
    minimum, top = settings["minimum"], settings["top"]
    decisions = list(range(lookback, len(days)-2, interval))
    passing = [0] * len(decisions)
    final = []
    with localcontext() as ctx:
        ctx.prec = 80
        for code in members:
            values = data["dollars"][code]
            require(len(values) == len(days), "Incomplete liquidity history")
            sums = [Decimal(0)]
            for raw in values:
                value = Decimal(raw)
                require(value.is_finite() and value > 0, "Invalid liquidity history")
                sums.append(sums[-1] + value)
            for j, i in enumerate(decisions):
                if sums[i+1] - sums[i+1-lookback] >= minimum * lookback:
                    passing[j] += 1
                    if i == decisions[-1]:
                        final.append(code)
    return dict(packet=PACKET, counts=data["counts"], decisions=len(decisions),
                first=days[decisions[0]], last=days[decisions[-1]], fewest=min(passing),
                most=max(passing), shortfalls=sum(n < top for n in passing),
                shortfall_dates=[days[i] for i,n in zip(decisions,passing) if n < top],
                last_pass=sorted(final), research_authorized=False)


if __name__ == "__main__":
    from quantlab import explore_studio
    screen = stock_archive_screen
    dbfile = screen.dates.DEFAULT_DATABASE
    require(not dbfile.with_name(dbfile.name + ".wal").exists(), "Archive is being updated")
    with screen.duckdb.connect(str(dbfile), read_only=True, config=screen.clean.CONFIG) as db:
        db.begin()
        key = prepare(db, explore_studio.prepare_root(explore_studio.DEFAULT_ROOT))
        print(key)
        require(key == PACKET, "Sample differs from the reviewed version")
