"""Rebuild discovery windows from verified bars, before filtering by historical grades."""
from pathlib import Path
from bisect import bisect_left
import numpy as np
import pandas as pd


def accepted(b, actions):
    """Recheck nonstandard statuses against adjacent positive, observed closes."""
    p, a, r = (b[k].to_numpy(float) for k in ("px", "adj", "ret"))
    i, ids, status = (b[k].to_numpy() for k in ("i", "id", "status"))
    valid = (
        np.isfinite(p)
        & np.isfinite(a)
        & (p > 0)
        & (a > 0)
        & np.isfinite(r)
        & (r > -1)
        & ~b.recovered.to_numpy(bool)
        & (b.volume.to_numpy(float) > 0)
        & np.isfinite(b.volume.to_numpy(float))
    )
    same = (ids == np.roll(ids, 1)) & (i == np.roll(i, 1) + 1)
    if not len(same):
        return valid
    same[0] = False
    prev, adj = np.roll(p, 1), np.roll(a, 1)
    observed = (
        np.isfinite(p)
        & np.isfinite(a)
        & (p > 0)
        & (a > 0)
        & ~b.recovered.to_numpy(bool)
    )
    observed &= (b.volume.to_numpy(float) > 0) & np.isfinite(b.volume.to_numpy(float))
    ix = np.flatnonzero(
        valid
        & same
        & np.isin(status, [10, 11])
        & (r > -0.5)
        & (r < 1)
        & np.roll(observed, 1)
    )
    ok = valid & (status == 9)
    for k in ix:
        key = (ids[k], i[k])
        if status[k] == 10:
            cash = actions.get(key)
            ok[k] = (
                cash is not None
                and np.isfinite(cash) and 0 < cash < prev[k]
                and abs(r[k] - ((p[k] + cash) / prev[k] - 1)) < 1e-12
                and abs(a[k] / adj[k] - p[k] / (prev[k] - cash)) <= 0.0001
            )
        else:
            ok[k] = (
                key not in actions
                and round(a[k], 4) == a[k]
                and round(adj[k], 4) == adj[k]
                and abs(r[k] - (p[k] / prev[k] - 1)) < 1e-12
                and abs(a[k] - (1 + r[k]) * adj[k]) <= 0.00005 * (2 + r[k])
            )
    return ok


def events(db, path, days):
    index = {d: i for i, d in enumerate(days)}
    actions = {}
    for key, d, n, kind, amount, wrong in (
        db.read_parquet(str(path))
        .project("id,ex_date::date,events,kind,amount,wrong_unit")
        .fetchall()
    ):
        pair = (key, index.get(str(d)))
        actions[pair] = (
            amount
            if (pair not in actions and n == 1 and kind == "cash" and wrong is False)
            else None
        )
    return actions


def normalize(b, days, basis):
    if b.empty:
        return np.empty(0)
    if (
        not len(days)
        or days[-1] > "2020-12-31"
        or b.i.min() < 0
        or b.i.max() >= len(days)
    ):
        raise ValueError("Outside frozen calendar")
    vol = b.volume.to_numpy(dtype=float, copy=True)
    indices = b.i.to_numpy()
    for key, pos in b.groupby("id", sort=False).indices.items():
        schedule = basis[key]
        if schedule is None:
            vol[pos] = np.nan
            continue
        if schedule.fetched < days[-1]:
            raise ValueError("Stale split schedule")
        cuts = [bisect_left(days, d) for d in schedule.dates]
        factors = np.array([float(f) for f in schedule.factors])
        if not np.isfinite(factors).all() or (factors <= 0).any():
            raise ValueError("Unrepresentable split ratio")
        vol[pos] /= factors[np.searchsorted(cuts, indices[pos], side="right")]
    return vol


def build(db, folder, days, fills, basis, output=None, reconcile=None):
    """Stream one disjoint receipt partition at a time. Retain all non-return exclusions."""
    if not all(a < b for a, b in zip(days, days[1:])) or any(
        k < 252 or k >= len(days) for k in fills
    ):
        raise ValueError("Invalid signal calendar")
    folder = Path(folder)
    if output is not None:
        output = Path(output)
        output.mkdir(parents=True, exist_ok=False)
    actions = events(
        db,
        folder
        / (
            "all_actions.parquet"
            if (folder / "all_actions.parquet").exists()
            else "actions.parquet"
        ),
        days,
    )
    seen, windows = set(), []
    for part in sorted(folder.glob("bars-*.parquet")):
        b = (
            db.read_parquet(str(part))
            .project("id,i,px,adj,volume,recovered,ret,status" + (",unmatched" if reconcile else ""))
            .order("id,i")
            .df()
        )
        if b.empty:
            continue
        ids = set(b.id.unique())
        if seen & ids or b.duplicated(["id", "i"]).any():
            raise ValueError("Repeated or partitioned price history")
        seen.update(ids)
        raw = normalize(b, days, basis)
        verified = accepted(b, actions)
        if reconcile is not None:
            added = reconcile(b, days)
            if (added.shape != verified.shape or added.dtype != bool
                    or not b.status[added].isin([4, 5, 13]).all()
                    or not np.isfinite(b.ret[added]).all()
                    or (b.ret[added] <= -1).any()):
                raise ValueError("Invalid reconciliation result")
            verified |= added
        if output is not None:
            picked = b.loc[verified, ["id", "i", "px", "ret", "status"]]
            db.from_df(picked).write_parquet(
                str(output / part.name), compression="zstd"
            )
        ix = np.flatnonzero(b.i.isin(np.asarray(fills) - 1).to_numpy() & verified)
        ix = ix[ix >= 251]
        lo = ix - 251
        mask = (b.id.to_numpy()[lo] == b.id.to_numpy()[ix]) & (
            b.i.to_numpy()[ix] - b.i.to_numpy()[lo] == 251
        )
        ix = ix[mask]

        def total(v, n):
            sums = np.r_[0.0, np.cumsum(v, dtype=float)]
            return sums[ix + 1] - sums[ix + 1 - n]

        ix = ix[total(~verified, 252) == 0]
        if not len(ix):
            continue
        p = b.px.to_numpy(float)
        r = np.where(verified, b.ret.to_numpy(float), 0.0)
        log = np.log1p(r)
        dv = raw * p
        valid = np.isfinite(dv) & (dv > 0)

        # Use direct reductions to avoid catastrophic cancellation across listings.
        def trailing(v):
            return np.lib.stride_tricks.sliding_window_view(v, 63)[ix - 62]

        windows.append(
            pd.DataFrame(
                dict(
                    id=b.id.to_numpy()[ix],
                    k=b.i.to_numpy()[ix] + 1,
                    px=p[ix],
                    adv=trailing(np.where(valid, dv, np.nan)).mean(axis=1),
                    old_adv=trailing(b.volume.to_numpy(float) * p).mean(axis=1),
                    old_exact=total(b.status.to_numpy() != 9, 252) == 0,
                    momentum_63=np.expm1(total(log, 63)),
                    momentum_126=np.expm1(total(log, 126)),
                    momentum_252=np.expm1(total(log, 252)),
                    volatility_63=trailing(r).std(axis=1, ddof=1) * np.sqrt(252),
                )
            )
        )
    if not windows:
        raise ValueError("No eligible paths")
    return pd.concat(windows, ignore_index=True)


def scoped(source, allow_missing_isin=False):
    """Missing identities are held unless an unambiguous listing-month is explicitly requested."""
    fallback = (
        "local_codes=1 and stable_ids=1 and code is not null and trim(code)<>''"
        if allow_missing_isin
        else "false"
    )
    return f"""with lines as (
      select *,case when regexp_full_match(upper(trim(isin)), '[A-Z]{{2}}[A-Z0-9]{{9}}[0-9]') then upper(trim(isin)) end ident,
             date_trunc('month',fill) ym from {source}
    ), counts as (
      select *, count(distinct id) over(partition by market,currency,ym,ident) local_lines,
        count(distinct (market,id)) over(partition by ym,ident) global_lines,
        count(*) over(partition by market,currency,ym,upper(trim(code))) local_codes,
        count(*) over(partition by market,currency,ym,id) stable_ids from lines
    ) select * exclude(ident,ym,local_lines,global_lines,local_codes,stable_ids),
      case when ident is not null then local_lines when (isin is null or trim(isin)='') and {fallback} then 1 else 0 end isin_lines,
      case when ident is not null then global_lines else 0 end global_isin_lines,
      case when ident is null then 'missing_or_invalid' when local_lines>1 then 'multiple' else 'unique' end identity_reason
      from counts"""
