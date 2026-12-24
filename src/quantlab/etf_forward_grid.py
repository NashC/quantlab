"""Retrospective annual tests with independent entry from cash in each fold."""
from collections import defaultdict

from quantlab import archive_strategy, etf_builder, etf_grid, etf_walk
from quantlab.historian import require


def evaluate(days, run):
    require(len(days)>1 and days[0]<days[-1], "Expected ordered days")
    years = defaultdict(list)
    first, last = int(days[0][:4]), int(days[-1][:4])
    calendar = etf_walk._calendar(first,last)
    require(list(days)==[d for d in calendar if days[0]<=d<=days[-1]], "Expected consecutive sessions")
    for d in calendar:
        years[int(d[:4])].append(d)
    folds = []
    for y in range(first+2,last+1):
        start, end = years[y-2][0], years[y-1][-1]
        if start<days[0] or years[y][-1]>days[-1]:
            continue
        trials = []
        for width,schedule in etf_grid.CASES:
            a = run(start,end,width,schedule)["strategy"]
            trials.append(dict(lookback=width, frequency=schedule, wealth=a["ending_wealth"]))
        require(all(t["wealth"]>0 and t["wealth"]<float("inf") for t in trials), "Invalid training wealth")
        best = max(trials,key=lambda t:t["wealth"])
        accounts = run(years[y][0],years[y][-1],best["lookback"],best["frequency"])
        folds.append(dict(year=y,train_start=start,train_end=end,test_start=years[y][0],
                          test_end=years[y][-1], candidates=trials,winner=best,
                          strategy=accounts["strategy"],baseline=accounts["reset"]))
    require(folds,"Select at least three complete calendar years")
    return dict(folds=folds,retrospective=True,research_authorized=False)


def analyze(plan,packet,values,volume,benchmark):
    require(not {"portfolio","trial","risk"}.intersection(plan),"Use a standard or custom strategy")
    require(plan["end"]<="2020-12-31","Discovery ends on 2020-12-31")
    days = packet["days"]
    def run(start,end,width,schedule):
        settings = dict(plan["settings"],lookback=width,frequency=schedule)
        def simulate(spec,adjust=None):
            return archive_strategy.simulate(days,plan["symbols"],values,spec,volume,benchmark,
                                             window=(start,end),adjust=adjust)
        if "builder" in plan:
            return etf_builder.run(dict(plan,settings=settings,start=start,end=end),simulate,packet)["accounts"]
        return simulate(settings)["accounts"]
    return evaluate(days[days.index(plan["start"]):days.index(plan["end"])+1],run)
