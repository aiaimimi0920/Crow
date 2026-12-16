"""Check mortgage growth against booked sales and household deposits at update."""

from collections import Counter, defaultdict

from . import city_resale_flowkernel as flow
from . import city_resale_stockload as prior
from .city_direction import direction
from .city_fold_harness import project

KNOWN = {"2015", "2021", "2023"}


def evidence(row):
    if not row:
        return None
    rates = tuple(
        row[k + "_yoy_tenths"] for k in ("mortgage", "deposit", "sales_value")
    )
    if None in rates:
        return None
    return rates


def decide(f, initial, rates, turn):
    a = f["A"]
    p = dict.fromkeys(Study.ARMS, a)
    p.update(N=f["N"], D=f["D"], C=f["B"])
    if direction(initial) != -1 or direction(a) != 1:
        return p
    if turn is None:
        raise ValueError("unmatched upward transition")
    p["T"] = p["C"]
    if not rates:
        return p
    mortgage, deposit, sales = rates
    slow = mortgage + 1 < min(deposit, sales)
    local_up, local_turn = turn
    rules = {
        "B": slow,
        "Y": mortgage + 1 < sales,
        "P": mortgage + 1 < deposit,
        "H": max(mortgage, deposit) + 1 < sales,
        "R": slow and not local_turn,
        "L": slow and not local_up,
        "T": slow or p["C"] != a,
    }
    value = -min(abs(initial), abs(a))
    p.update({k: value for k, yes in rules.items() if yes})
    return p


def audit(rows):
    out = prior.audit(rows)
    groups = defaultdict(Counter)
    months = defaultdict(Counter)
    origins = defaultdict(set)
    for w in rows:
        t = w["origin"]
        for c in w["cities"].values():
            if "upturn" not in c:
                continue
            tags = ["all"]
            if c["rates"] is not None:
                tags.append("observed")
            if c["forecast_sign"]["B"] != c["forecast_sign"]["A"]:
                m = c["load"][0]
                y = c["observed_sign"]
                months[m].update(n=1, net=-y)
                origins[m].add(t)
                tags.extend(
                    [
                        "changed",
                        "sync" if m == c["year_end"] else "previous",
                        "local_turn" if c["upturn"][1] else "not_local_turn",
                        "known" if t[:4] in KNOWN else "other",
                    ]
                )
            path = c["outcome"]
            for key in tags:
                groups[key].update(
                    n=1,
                    correct=int(path["truth"] > 0),
                    net=-path["truth"] if "changed" in tags else 0,
                    never=int(path["truth"] < 0 and not path["first_peak"]),
                    brief=int(
                        path["truth"] < 0
                        and path["first_peak"]
                        and not path["first_up"]
                    ),
                )
    net = [r["net"] for r in months.values()]
    out["credit"] = {
        "groups": dict(groups),
        "reports": dict(months),
        "multiple_dates": {m: sorted(ts) for m, ts in origins.items() if len(ts) > 1},
        "drop_best": sum(net) - max([0, *net]),
    }
    return out


class Study(prior.Study):
    ARMS = prior.Study.ARMS + "T"
    PAIRS = (*prior.Study.PAIRS, "T-N", "B-T")

    audit = staticmethod(audit)

    def replay(self, windows, clock, book, ids, train):
        rows = super().replay(windows, clock, book, ids, train)
        _, (((_, records), _), _, _) = book
        index = {r["observation_month"]: r for r in records}
        for w in rows:
            for k, c in w["cities"].items():
                row = index[c["load"][0]] if c["load"][0] else None
                if row and row["public_by_day"] >= c["issued"]:
                    raise ValueError("late mortgage evidence")
                rates = evidence(row)
                f = decide(c["forecast_pct"], c["first_a"], rates, c.get("upturn"))
                w["cities"][k] = {**project(c, f), "rates": rates}
        return rows

    def extra_checks(self, stats, transfer, checks):
        if self.stage == "initial":
            return super().extra_checks(stats, transfer, checks)
        flow.extra_checks(stats, transfer, checks)
        for name, g in (("main", stats["joint"]), ("extra", transfer["market16"])):
            z = g["all"]
            cr = z["audit"]["credit"]
            checks[name + "_without_month"] = z["audit"]["rebound"]["drop_month"] > 0
            checks[name + "_controls"] = (
                min(z["pairs"]["B-" + a]["net"] for a in "CYPHRLT") > 0
            )
            checks[name + "_without_report"] = cr["drop_best"] > 0
            checks[name + "_other_years"] = (
                cr["groups"].get("other", {}).get("net", 0) > 0
            )
        return {}
