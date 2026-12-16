"""Compare the last observed change in momentum to the quarter-wide move."""

from collections import Counter
from datetime import date

from . import city_resale_billturn as market
from . import city_resale_costdemand as demand
from . import city_resale_moneycost as cost
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_fundlag import unique_actions


def edge(cal, m, issued, cities):
    def move(pair):
        x, y = pair
        return int(y > x + 1) - int(x > y + 1)

    return sum(move(prices(cal, m, k, 2, issued)) for k in cities)


def refresh(ev, changes):
    c = ev["votes"]["C"]
    a, b = (c * x for x in changes)
    return {
        **ev,
        "edge": changes,
        "votes": {
            "B": c if min(a, b) > 0 else 0,
            "C": c,
            "Y": c if a > 0 else 0,
            "P": c if b > 0 else 0,
            "H": c if min(a, b) >= 0 else 0,
        },
    }


def audit(rows):
    out = market.audit(rows)
    actions = []
    subset = Counter()
    years = Counter()
    months = []
    for w in rows:
        cells = w["cities"]
        head = next(iter(cells.values()))
        if "credit_turn" not in head:
            continue
        ev = head["credit_turn"]
        m = head["year_end"]
        months.append(m)
        for k, c in cells.items():
            f = c["forecast_sign"]
            confirmed = f["C"] != f["A"] and ev["tag"] == "confirmed"
            if confirmed:
                subset.update(n=1, net=f["C"] * c["observed_sign"])
            if f["B"] == f["A"]:
                continue
            gain = f["B"] * c["observed_sign"]
            actions.append([c["issued"], k, m, ev["month"], gain, f["B"]])
            years[w["origin"][:4]] += gain
            if confirmed:
                subset.update(kept=1, kept_net=gain)
    out["edge"] = {
        "months": months,
        "actions": actions,
        "years": dict(years),
        "confirmed": subset,
        "without_2023": sum(years.values()) - years["2023"],
        "other_years": sum(v for k, v in years.items() if k not in demand.KNOWN),
    }
    return out


def reconcile(result, parent):
    current = result["revision"]
    for scope in ("results", "transfer"):
        for name, g in current[scope].items():
            for stage in ("initial", "revision"):
                for period in ("all", "recent"):
                    subset = result[stage][scope][name][period]["audit"]["edge"][
                        "confirmed"
                    ]
                    reference = parent[stage][scope][name][period]["audit"][
                        "transmission"
                    ]
                    if subset["net"] != sum(reference["years"].values()) or subset[
                        "n"
                    ] != reference["groups"].get("confirmed", {}).get("n", 0):
                        raise ValueError("unmatched sales subset")
            early = result["initial"][scope][name]["all"]["audit"]["edge"]
            late = g["all"]["audit"]["edge"]
            late["unique"] = unique_actions(early, late, 0)
            if name in ("joint", "market16"):
                current["checks"][name + "_unique"] = late["unique"]["net"] > 0


class Study(demand.Study):
    audit = staticmethod(audit)

    def replay(self, windows, clock, book, ids, train):
        rows = super().replay(windows, clock, book, ids, train)
        pair = book[1][0][0]
        for w in rows:
            cells = w["cities"]
            info = clock[w["origin"]]
            issued = info["issued_on"]
            m = date.fromisoformat(info["reference_month"] + "-01")
            shifts = tuple(edge(cal, m, issued, cells) for cal in pair)
            ev = refresh(next(iter(cells.values()))["credit_turn"], shifts)
            for k, c in cells.items():
                f = market.decide(
                    c["forecast_pct"], ev["votes"], ev["market"], c["ticks"]
                )
                cells[k] = {**project(c, f), "credit_turn": ev, "issued": issued}
        return rows

    @staticmethod
    def extra_checks(stats, transfer, checks):
        cost.Study.extra_checks(stats, transfer, checks)
        for name, g in (("main", stats["joint"]), ("extra", transfer["market16"])):
            detail = g["all"]["audit"]["edge"]
            for key in ("without_2023", "other_years"):
                checks[name + "_" + key] = detail[key] > 0
        return {}
