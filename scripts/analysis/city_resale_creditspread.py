"""Is cheaper interbank money accompanied by stronger relative credit growth?"""

from collections import Counter, defaultdict
from datetime import date

from src.analysis.six_month.contracts import add_months

from . import city_resale_billturn as market
from . import city_resale_moneycost as cost
from .city_fold_harness import project
from .city_resale_costdemand import KNOWN
from .city_resale_downsplit import SEEN
from .city_resale_fundlag import unique_actions


def rotation(calendar, month, issued):
    if not month:
        return "missing", 0, 0
    end = date.fromisoformat(month + "-01")
    months = [add_months(end, -i) for i in range(6)]
    if any(months[-1] < date(y, 1, 1) <= end for y in (2015, 2023)):
        return "break", 0, 0
    if any(m not in calendar or calendar[m][0] >= issued for m in months):
        return "missing", 0, 0
    loans, deposits = zip(*(calendar[m][1] for m in months), strict=True)
    loan = cost.compare(loans[3:], loans[:3])
    spread = cost.compare(loans[3:] + deposits[:3], loans[:3] + deposits[3:])
    if not loan or not spread:
        state = "uncertain"
    else:
        state = "paired" if loan == spread else "mixed"
    return state, loan, spread


def signal(ev, evidence):
    state, loan, spread = evidence
    pair = cost.agree(loan, spread)
    rates = cost.agree(*ev["annual"])
    return {
        **ev,
        "state": state,
        "votes": {
            "B": cost.agree(pair, rates),
            "C": pair,
            "Y": loan,
            "P": spread,
            "H": rates,
        },
    }


def audit(rows):
    out = market.audit(rows)
    states, years = Counter(), Counter()
    months, actions = [], []
    groups = defaultdict(Counter)
    for w in rows:
        cells = w["cities"]
        head = next(iter(cells.values()))
        if "credit_turn" not in head:
            continue
        ev = head["credit_turn"]
        states[ev["state"]] += 1
        m = head["year_end"]
        months.append(m)
        for k, c in cells.items():
            f = c["forecast_sign"]
            if f["B"] not in (f["H"], f["A"]):
                raise ValueError("unexpected action outside rate control")
            if f["H"] == f["A"]:
                continue
            gain = f["H"] * c["observed_sign"]
            kept = f["B"] != f["A"]
            status = "kept" if kept else "removed"
            side = "up" if f["H"] > 0 else "down"
            groups[status + "_" + side].update(
                n=1, gained=int(gain > 0), lost=int(gain < 0), net=gain
            )
            if kept:
                actions.append([c["issued"], k, m, ev["month"], gain, f["B"]])
                years[w["origin"][:4]] += gain
    out["creditspread"] = {
        "states": states,
        "groups": groups,
        "months": months,
        "actions": actions,
        "years": years,
    }
    return out


class Study(cost.Study):
    audit = staticmethod(audit)

    def __init__(self, rates, public, actual):
        super().__init__(rates.public, rates.actual)
        self.balances = public
        self.acquired = actual

    def replay(self, windows, clock, book, ids, train):
        rows = super().replay(windows, clock, book, ids, train)
        for w in rows:
            issued = clock[w["origin"]]["issued_on"]
            cells = w["cities"]
            old = next(iter(cells.values()))["credit_turn"]
            ev = signal(old, rotation(self.balances, old["month"], issued))
            ev["retrieved"] = old["retrieved"] and self.acquired < issued
            for k, c in cells.items():
                f = market.decide(
                    c["forecast_pct"], ev["votes"], ev["market"], c["ticks"]
                )
                if f["H"] != c["forecast_pct"]["C"]:
                    raise ValueError("unmatched interest-only forecast")
                cells[k] = {**project(c, f), "credit_turn": ev, "issued": issued}
        return rows

    @staticmethod
    def extra_checks(stats, transfer, checks):
        cost.Study.extra_checks(stats, transfer, checks)
        for name, g in (stats | transfer).items():
            for period in ("all", "recent"):
                z = g[period]
                groups = z["audit"]["creditspread"]["groups"]
                for key, inverse in (("gained", "lost"), ("lost", "gained")):
                    for prefix, pair, metric in (
                        ("kept", "B-A", key),
                        ("removed", "B-H", inverse),
                    ):
                        n = sum(
                            v[key] for k, v in groups.items() if k.startswith(prefix)
                        )
                        if n != z["pairs"][pair][metric]:
                            raise ValueError("unmatched interest attribution")
            if name in ("joint", "market16"):
                years = g["all"]["audit"]["creditspread"]["years"]
                for tag, omit in (
                    ("2023", {"2023"}),
                    ("old", KNOWN),
                    ("seeds", SEEN),
                    ("six", KNOWN | SEEN),
                ):
                    checks[name + "_omit_" + tag] = (
                        sum(x for y, x in years.items() if y not in omit) > 0
                    )
        return {}


def reconcile(results):
    current = results["revision"]
    for scope in ("results", "transfer"):
        for name, g in current[scope].items():
            early = results["initial"][scope][name]["all"]["audit"]["creditspread"]
            late = g["all"]["audit"]["creditspread"]
            for i, label in enumerate(("price", "report")):
                late[label] = unique_actions(early, late, i)
                if name in ("joint", "market16"):
                    current["checks"][name + "_unique_" + label] = (
                        late[label]["net"] > 0
                    )
