"""Exploratory paired excess-return intervals for a frozen sweep."""
from math import ulp, erfc, fsum, sqrt, isfinite
from statistics import NormalDist

from quantlab.historian import require


def paired(accounts, planned):
    """Net daily differences against reset. Include entry fees and all planned tests."""
    require(type(planned) is int and 1 <= planned <= 144, "Invalid trial count")
    def returns(label):
        values = [10000., *map(float, accounts[label]["wealth"])]
        require(all(isfinite(x) and x > 0 for x in values), "Invalid account values")
        return [v/u-1 for u,v in zip(values, values[1:])]

    a,b = returns("strategy"),returns("monthly")
    n = len(a)
    require(n == len(b) and n > 21, "Expected matching series")
    differences = [x-y for x,y in zip(a,b)]
    require(all(map(isfinite,differences)), "Nonfinite daily excess")
    mean = fsum(differences)/n
    # Constant returns can vary by a few ulps after dividing rounded wealth.
    resolution = 8 * ulp(max(1.,max(map(abs,a)),max(map(abs,b))))
    variable = max(differences)-min(differences) > resolution
    centered = [x-mean for x in differences]
    # Newey-West with Bartlett weights, fixed one-month (21 session) bandwidth.
    lag = 21
    variance = fsum((1 if k == 0 else 2*(1-k/(lag+1))) *
                    fsum(x*y for x,y in zip(centered, centered[k:])) for k in range(lag+1))/n**2
    require(isfinite(variance) and variance >= -1e-20, "Invalid paired variance")
    margin = 252*sqrt(max(0., variance))*NormalDist().inv_cdf(1-.025/planned)
    # A degenerate variance cannot support a normal approximation.
    probability = erfc(abs(mean)/sqrt(2*variance)) if variable and variance > 0 else None
    return dict(raw_p=probability, matches_reset=a==b, annual_mean=252*mean, low=252*mean-margin, high=252*mean+margin,
                planned=planned, sessions=n, lag=lag)


def family(rows):
    """Holm adjustment with failed and degenerate trials retained in the family."""
    n = len(rows)
    require(1 <= n <= 144, "Invalid family size")
    valid = []
    paths = {}
    output = []
    for i,row in enumerate(rows):
        require(row["index"] == i and row["total"] == n and
                row["state"] in ("COMPLETE","FAILED"), "Incomplete sweep")
        item = dict(trial=i+1, state=row["state"], adjusted=None)
        output.append(item)
        if row["state"] == "FAILED":
            continue
        st = row["statistics"]
        require(st["planned"] == n, "Wrong statistical family")
        item.update(stats=st, first=paths.setdefault(row["path_id"],i+1))
        p = st["raw_p"]
        if p is not None:
            require(isfinite(p) and 0 <= p <= 1, "Invalid probability")
            valid.append((p,i))
    prior = 0.
    for rank,(p,i) in enumerate(sorted(valid)):
        prior = max(prior,min(1.,(n-rank)*p))
        output[i]["adjusted"] = prior
    return output


def render_family(rows):
    results = family(rows)
    parts = []
    def probability(p):
        return "—" if p is None else ("&lt;0.0001" if p < .0001 else f"{p:.4f}")
    for item in results:
        trial = item["trial"]
        if item["state"] == "FAILED":
            parts.append(f'<tr><td>{trial}</td><td colspan="5">Failed · retained in count</td></tr>')
            continue
        s = item["stats"]
        interval = "—" if s["raw_p"] is None else f'{s["low"]:+.2%} to {s["high"]:+.2%}'
        parts.append(f'<tr><td>{trial}</td><td>{item["first"]}</td>'
                     f'<td>{s["annual_mean"]:+.2%}</td><td>{interval}</td>'
                     f'<td>{probability(s["raw_p"])}</td><td>{probability(item["adjusted"])}</td></tr>')
    return f"""<section><h2>All {len(rows)} planned trials</h2>
<p>Annualized arithmetic differences in daily net returns versus each trial’s equal reset.
Intervals use a Bonferroni correction. Two-sided normal tests use 21-lag Newey–West
errors and Holm adjustment. Dashes indicate no usable variance. Repeated paths and failed
trials stay in the count. First path identifies the first trial with identical strategy wealth.</p>
<p>Exploratory estimates only. Adjustment covers this sweep and cannot account for earlier searches.</p>
<table><thead><tr><th>Trial</th><th>First path</th><th>Mean excess</th><th>95% interval</th>
<th>Raw p</th><th>Holm p</th></tr></thead><tbody>{"".join(parts)}</tbody></table></section>"""
