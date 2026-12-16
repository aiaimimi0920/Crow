"""Disentangle resale-led weakness from declines despite lower funding costs."""

from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction

from . import city_resale_billturn as market
from . import city_resale_costedge as prior
from . import city_resale_moneycost as cost
from .city_fold_harness import project
from .city_resale_costdemand import KNOWN
from .city_resale_fundlag import unique_actions

SEEN = {"2019", "2021"}


def split(ev):
    u, n = ev["edge"]
    a, b = ev["annual"]
    q, r = (x or 0 for x in ev["momentum"])
    lag = a == b == -1 and min(q, r, n) > 0 and u < 0
    broad = max(q, r, n, u) < 0 and 0 not in (a, b) and 1 in (a, b)
    return {
        "B": -int(lag or broad),
        "C": ev["votes"]["B"],
        "Y": -int(lag),
        "P": -int(broad),
        "H": -int(u < 0),
    }


def separate(t):
    m = date.fromisoformat(t)
    return all(
        abs(12 * (m.year - y) + m.month - k) >= 6
        for y, k in ((2019, 9), (2019, 10), (2021, 5), (2021, 6))
    )


def audit(rows):
    out = market.audit(rows)
    months, actions = [], []
    years = Counter()
    paths = {arm: defaultdict(Counter) for arm in "YP"}
    distinct = 0
    for w in rows:
        cells = w["cities"]
        head = next(iter(cells.values()))
        if "credit_turn" not in head:
            continue
        ev = head["credit_turn"]
        t = w["origin"]
        m = head["year_end"]
        months.append(m)
        pool = []
        changed = []
        for k, c in cells.items():
            f = c["forecast_sign"]
            if f["A"] > 0:
                pool.append(-c["observed_sign"])
            if (f["B"] != f["A"]) != sum(f[k] != f["A"] for k in "YP"):
                raise ValueError("unmatched warning paths")
            if f["B"] == f["A"]:
                continue
            gain = -c["observed_sign"]
            changed.append(gain)
            actions.append([c["issued"], k, m, ev["month"], gain, -1])
        if not changed:
            continue
        arm = "Y" if ev["votes"]["Y"] else "P"
        net = sum(changed)
        years[t[:4]] += net
        if separate(t):
            distinct += net
        paths[arm][t[:4]].update(
            n=len(changed),
            gained=changed.count(1),
            lost=changed.count(-1),
            net=net,
            matched=float(Fraction(len(changed) * sum(pool), len(pool))),
        )

    def omit(years_to_drop):
        return sum(v for k, v in years.items() if k not in years_to_drop)

    out["split"] = {
        "months": months,
        "actions": actions,
        "paths": paths,
        "years": years,
        "without_2023": omit({"2023"}),
        "other_years": omit(KNOWN),
        "omit_seeds": omit(SEEN),
        "omit_six": omit(KNOWN | SEEN),
        "disjoint": distinct,
    }
    return out


class Study(prior.Study):
    audit = staticmethod(audit)

    def replay(self, windows, clock, book, ids, train):
        rows = super().replay(windows, clock, book, ids, train)
        for w in rows:
            cells = w["cities"]
            old = next(iter(cells.values()))["credit_turn"]
            ev = {**old, "votes": split(old)}
            for k, c in cells.items():
                f = market.decide(
                    c["forecast_pct"], ev["votes"], ev["market"], c["ticks"]
                )
                if f["C"] != c["forecast_pct"]["B"]:
                    raise ValueError("different last-month control")
                cells[k] = {**project(c, f), "credit_turn": ev}
        return rows

    @staticmethod
    def extra_checks(stats, transfer, checks):
        cost.Study.extra_checks(stats, transfer, checks)
        for name, g in (stats | transfer).items():
            for period in ("all", "recent"):
                z = g[period]
                audit = z["audit"]
                paths = audit["split"]["paths"]
                cells = [x for years in paths.values() for x in years.values()]
                if (
                    any(
                        sum(x[k] for x in cells) != z["pairs"]["B-A"][k]
                        for k in ("gained", "lost", "net")
                    )
                    or abs(
                        sum(x["matched"] for x in cells)
                        - audit["credit_turn"]["matched_net"]
                    )
                    > 1e-8
                ):
                    raise ValueError("unmatched warning attribution")
            detail = g["all"]["audit"]["split"]
            if name in ("joint", "market16"):
                for key in (
                    "without_2023",
                    "other_years",
                    "omit_seeds",
                    "omit_six",
                    "disjoint",
                ):
                    checks[name + "_" + key] = detail[key] > 0
                for arm, years in detail["paths"].items():
                    checks[name + "_without_seen_" + arm] = (
                        sum(v["net"] for y, v in years.items() if y not in SEEN) > 0
                    )
            elif name in ("primary", "external"):
                checks[name + "_without_seen"] = detail["omit_seeds"] >= 0
        return {}


def reconcile(results):
    current = results["revision"]
    for scope in ("results", "transfer"):
        for name, g in current[scope].items():
            early = results["initial"][scope][name]["all"]["audit"]["split"]
            late = g["all"]["audit"]["split"]
            late["unique"] = unique_actions(early, late, 0)
            if name in ("joint", "market16"):
                current["checks"][name + "_unique"] = late["unique"]["net"] > 0
