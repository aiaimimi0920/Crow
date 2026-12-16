"""Separate a common bank balance cycle from changes in the credit spread."""

from collections import Counter, defaultdict
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from . import city_resale_billturn as market
from . import city_resale_creditspread as prior
from .city_direction import direction
from .city_fold_harness import project
from .city_resale_moneycost import agree


def cycle(ev, deposit):
    old = ev["votes"]
    loan, rate = old["Y"], old["H"]
    both = agree(loan, deposit)
    return {
        **ev,
        "growth_votes": [loan, deposit],
        "votes": {
            "B": agree(both, rate),
            "C": old["B"],
            "Y": both,
            "P": agree(loan, rate),
            "H": agree(deposit, rate),
        },
    }


def path(cal, k, t, truth):
    start = date.fromisoformat(t).replace(day=1)
    ticks = [cal[add_months(start, i)]["ticks"][k][0] for i in range(1, 7)]
    a, b = prod(ticks[:3]), prod(ticks[3:])
    if direction((a * b - 10**18) / 10**16) != truth:
        raise ValueError("unmatched six-month target")
    return direction(a - 10**9), direction(b - 10**9)


def attribution(rows, books):
    groups = defaultdict(Counter)
    n = net = 0
    delta = 0.0
    for w in rows:
        t = w["origin"]
        apart = not "2020-12" <= t[:7] <= "2021-11"
        for k, c in w["cities"].items():
            n += apart
            f = c["forecast_sign"]
            if f["B"] == f["A"]:
                continue
            vote, truth = f["B"], c["observed_sign"]
            gain = vote * truth
            if apart:
                net += gain
                y = c["observed_pct"]
                p = c["forecast_pct"]
                delta += abs(p["B"] - y) - abs(p["A"] - y)
            first, last = path(books[k], k, t, truth)
            tag = "up" if vote > 0 else "down"
            counter = groups[tag]
            counter.update(n=1, net=gain)
            for name, result in (("first", first), ("last", last), ("full", truth)):
                label = {0: "flat", 1: "agree", -1: "oppose"}[vote * result]
                counter[name + "_" + label] += 1
            if gain < 0:
                counter["wrong_after_support"] += int(first == vote)
    return {
        "paths": groups,
        "disjoint": {"n": n, "net": net, "mae_delta_pp": delta / n},
    }


class Study(prior.Study):
    def __init__(self, base, books):
        super().__init__(base, base.balances, base.acquired)
        self.deposits = {
            m: (d, (dep, loan)) for m, (d, (loan, dep)) in self.balances.items()
        }
        self.labels = {}
        for cal in books:
            for k in cal[max(cal)]["ticks"]:
                if k in self.labels:
                    raise ValueError("overlapping validation panels")
                self.labels[k] = cal

    def replay(self, windows, clock, book, ids, train):
        rows = super().replay(windows, clock, book, ids, train)
        for w in rows:
            cells = w["cities"]
            old = next(iter(cells.values()))["credit_turn"]
            issued = clock[w["origin"]]["issued_on"]
            _, dep, _ = prior.rotation(self.deposits, old["month"], issued)
            ev = cycle(old, dep)
            for k, c in cells.items():
                f = market.decide(
                    c["forecast_pct"], ev["votes"], ev["market"], c["ticks"]
                )
                if f["C"] != c["forecast_pct"]["B"]:
                    raise ValueError("different credit spread control")
                cells[k] = {**project(c, f), "credit_turn": ev}
        return rows

    def audit(self, rows):
        out = prior.audit(rows)
        summary = attribution(rows, self.labels)
        if sum(x["net"] for x in summary["paths"].values()) != sum(
            out["creditspread"]["years"].values()
        ):
            raise ValueError("inconsistent path attribution")
        out["cycle"] = summary
        return out

    @staticmethod
    def extra_checks(stats, transfer, checks):
        prior.Study.extra_checks(stats, transfer, checks)
        for name, g in (stats | transfer).items():
            apart = g["all"]["audit"]["cycle"]["disjoint"]
            if name in ("joint", "market16"):
                checks[name + "_disjoint"] = apart["net"] > 0
            elif name in ("primary", "external"):
                checks[name + "_disjoint"] = (
                    apart["net"] >= 0 and apart["mae_delta_pp"] <= 0
                )
        return {}
