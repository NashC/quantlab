"""Exploratory paired excess-return intervals for a frozen sweep."""
from math import fsum, sqrt, isfinite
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
    mean = fsum(differences)/n
    centered = [x-mean for x in differences]
    # Newey-West with Bartlett weights, fixed one-month (21 session) bandwidth.
    lag = 21
    variance = fsum((1 if k == 0 else 2*(1-k/(lag+1))) *
                    fsum(x*y for x,y in zip(centered, centered[k:])) for k in range(lag+1))/n**2
    require(isfinite(variance) and variance >= -1e-20, "Invalid paired variance")
    margin = 252*sqrt(max(0., variance))*NormalDist().inv_cdf(1-.025/planned)
    return dict(matches_reset=a==b, annual_mean=252*mean, low=252*mean-margin, high=252*mean+margin,
                planned=planned, sessions=n, lag=lag)
