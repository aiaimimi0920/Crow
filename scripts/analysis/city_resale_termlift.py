"""Use the published household total to constrain both components before voting."""

from collections import Counter, defaultdict

from . import city_resale_flowkernel as flow
from . import city_resale_termsplit as prior
from .city_direction import direction
from .city_fold_harness import project
from .city_resale_loanback import KNOWN


def interval(amount):
    v, r = amount["flow_yi"], amount["tick_yi"] / 2
    return v - r, v + r


def restrict(total, part, other):
    low = max(part[0], total[0] - other[1])
    high = min(part[1], total[1] - other[0])
    if low > high:
        raise ValueError("infeasible household flow")
    return low, high


def aggregate(terms, index, issued):
    if terms["state"] != "paired":
        return None
    result = {}
    for key in ("long", "short"):
        low = high = 0
        for month, weight in terms["coefficients"].items():
            row = index[month]
            if row["day"] >= issued or month > terms["month"]:
                raise ValueError("late household total")
            lo, hi = row[key]
            low += min(weight * lo, weight * hi)
            high += max(weight * lo, weight * hi)
        v, r = terms[key]
        if not v - r <= low <= high <= v + r:
            raise ValueError("widened term interval")
        result[key] = (low, high)
    return result


def eligible(f, first):
    return direction(first) == direction(f["A"]) == -1 and direction(f["U"]) == 1


def decide(f, first, terms, bounds, tick):
    a = f["A"]
    out = dict.fromkeys(prior.Study.ARMS, a)
    out.update(N=f["N"], D=f["D"])
    if not bounds or not eligible(f, first):
        return out
    (x, dx), (y, dy) = terms["long"], terms["short"]
    u, v = bounds["long"]
    m, n = bounds["short"]
    split = v < 0 < m
    flags = {
        "B": split,
        "C": x < -dx and y > dy,
        "Y": v < 0,
        "P": m > 0,
        "H": True,
        "R": min(u, m) > 0,
        "L": max(v, n) < 0,
        "T": split and tick > 1000,
    }
    out.update({k: min(-a, f["U"]) for k, yes in flags.items() if yes})
    return out


def audit(rows):
    out = flow.audit(rows)
    groups = defaultdict(Counter)
    reports = defaultdict(Counter)
    changes = Counter()
    ledger = {}
    for w in rows:
        t = w["origin"]
        head = next(iter(w["cities"].values()))
        if "bounds" not in head:
            continue
        bounds = head["bounds"]
        ev = head["terms"]
        resolved = []
        if bounds:
            for k, (low, high) in bounds.items():
                v, r = ev[k]
                if abs(v) <= r and (low > 0 or high < 0):
                    resolved.append(k)
        ledger[t] = {
            "month": ev["month"],
            "bounds": bounds,
            "resolved": resolved,
            "retrieved": ev["retrieved"],
        }
        for c in w["cities"].values():
            if not eligible(c["forecast_pct"], c["first_a"]):
                continue
            tags = ["eligible"]
            if bounds:
                tags.append("paired")
            f = c["forecast_sign"]
            y = c["observed_sign"]
            if f["B"] != f["A"]:
                changes[t] += y
                reports[ev["month"]].update(n=1, net=y)
                tags.extend(["changed", "known" if t[:4] in KNOWN else "other"])
                if f["C"] != f["B"]:
                    tags.append("new")
            for tag in tags:
                groups[tag].update(n=1, up=int(y > 0), net=y)
    out["lift"] = {
        "ledger": ledger,
        "groups": dict(groups),
        "reports": dict(reports),
        "drop_month": sum(changes.values()) - max([0, *changes.values()]),
        "drop_report": sum(changes.values())
        - max([0, *(v["net"] for v in reports.values())]),
    }
    return out


class Study(prior.Study):
    audit = staticmethod(audit)

    def __init__(self, index, calendars, retrieval, totals):
        super().__init__(index, calendars, retrieval)
        self.totals = totals

    def replay(self, windows, clock, book, ids, train):
        rows = super().replay(windows, clock, book, ids, train)
        for w in rows:
            cells = w["cities"]
            ev = next(iter(cells.values()))["terms"]
            bounds = aggregate(ev, self.totals, clock[w["origin"]]["issued_on"])
            for k, c in cells.items():
                f = c["forecast_pct"]
                if self.stage == "revision":
                    p = decide(f, c["first_a"], ev, bounds, c["ticks"][0])
                else:
                    p = f
                cells[k] = {**project(c, p), "bounds": bounds}
        return rows

    def extra_checks(self, stats, transfer, checks):
        if self.stage == "initial":
            return super().extra_checks(stats, transfer, checks)
        flow.extra_checks(stats, transfer, checks)
        for name, g in (("main", stats["joint"]), ("extra", transfer["market16"])):
            z = g["all"]
            detail = z["audit"]["lift"]
            checks[name + "_controls"] = all(
                z["pairs"]["B-" + a]["net"] >= 0 for a in "CYPHRLT"
            )
            checks[name + "_without_month"] = detail["drop_month"] > 0
            checks[name + "_without_report"] = detail["drop_report"] > 0
            checks[name + "_other_years"] = (
                detail["groups"].get("other", {}).get("net", 0) > 0
            )
        return {}
