"""Separate broad household credit contraction from a shift toward short debt."""

from collections import Counter, defaultdict
from datetime import date, timedelta

from . import city_resale_flowkernel as flow
from . import city_resale_loanback as prior
from .city_credit import signal
from .city_direction import direction
from .city_fold_harness import project


def evidence(calendars, issued):
    cutoff = date.fromisoformat(issued) - timedelta(days=1)
    long, short = [signal(cal, cutoff) for cal in calendars]
    for k in ("month", "visible_on", "coefficients"):
        if long.get(k) != short.get(k):
            raise ValueError("unmatched household series")
    if "coefficients" not in long:
        return {"month": long["month"], "state": long["state"]}
    return {
        "state": "paired",
        "month": long["month"],
        "visible_on": long["visible_on"],
        "coefficients": long["coefficients"],
        "long": (long["delta_yi"], long["radius_yi"]),
        "short": (short["delta_yi"], short["radius_yi"]),
    }


def decide(f, first, ev):
    a = f["A"]
    out = dict.fromkeys(Study.ARMS, a)
    out.update(N=f["N"], D=f["D"], C=f["B"])
    if direction(first) != -1 or direction(a) != 1 or ev["state"] != "paired":
        return out
    (x, dx), (y, dy) = ev["long"], ev["short"]
    both = x < -dx and y < -dy
    rules = {
        "B": both,
        "Y": x < -dx,
        "P": y < -dy,
        "H": x < -dx and y > dy,
        "R": x + y < -(dx + dy),
        "L": x < -dx and x + dx < y - dy,
        "T": both and direction(out["C"]) < 0,
    }
    out.update({k: max(first, -a) for k, yes in rules.items() if yes})
    return out


def audit(rows):
    out = flow.audit(rows)
    groups = defaultdict(Counter)
    reports = defaultdict(Counter)
    months = Counter()
    dates = defaultdict(set)
    ledger = {}
    for w in rows:
        t = w["origin"]
        head = next(iter(w["cities"].values()))
        if "terms" not in head:
            continue
        ev = ledger[t] = head["terms"]
        for c in w["cities"].values():
            if "upturn" not in c:
                continue
            tags = ["all", ev["state"]]
            if ev["state"] == "paired":
                tags.append(
                    "/".join(
                        "+" if v > r else "-" if v < -r else "0"
                        for v, r in (ev["long"], ev["short"])
                    )
                )
            f = c["forecast_sign"]
            y = c["observed_sign"]
            changed = f["A"] != f["B"]
            if changed:
                m = ev["month"]
                dates[m].add(t)
                months[t] -= y
                reports[m].update(n=1, net=-y)
                tags.extend(["changed", "known" if t[:4] in prior.KNOWN else "other"])
            for tag in tags:
                groups[tag].update(n=1, down=int(y < 0), net=-y if changed else 0)
    out["terms"] = {
        "ledger": ledger,
        "groups": dict(groups),
        "reports": dict(reports),
        "multiple_dates": {m: sorted(ts) for m, ts in dates.items() if len(ts) > 1},
        "drop_month": sum(months.values()) - max([0, *months.values()]),
        "drop_report": sum(months.values())
        - max([0, *(r["net"] for r in reports.values())]),
    }
    return out


class Study(prior.Study):
    audit = staticmethod(audit)

    def __init__(self, index, calendars, retrieval):
        super().__init__(index)
        self.calendars = calendars
        self.retrieval = retrieval

    def replay(self, windows, clock, book, ids, train):
        rows = super().replay(windows, clock, book, ids, train)
        for w in rows:
            issued = clock[w["origin"]]["issued_on"]
            ev = evidence(self.calendars, issued)
            ev["retrieved"] = evidence(self.retrieval, issued)["state"] == "paired"
            for k, c in w["cities"].items():
                f = decide(c["forecast_pct"], c["first_a"], ev)
                w["cities"][k] = {**project(c, f), "terms": ev}
        return rows

    def extra_checks(self, stats, transfer, checks):
        if self.stage == "initial":
            return super().extra_checks(stats, transfer, checks)
        flow.extra_checks(stats, transfer, checks)
        for name, g in (("main", stats["joint"]), ("extra", transfer["market16"])):
            z = g["all"]
            detail = z["audit"]["terms"]
            checks[name + "_controls"] = all(
                z["pairs"]["B-" + a]["net"] > 0 for a in "CYPHRLT"
            )
            checks[name + "_without_month"] = detail["drop_month"] > 0
            checks[name + "_without_report"] = detail["drop_report"] > 0
            checks[name + "_other_years"] = (
                detail["groups"].get("other", {}).get("net", 0) > 0
            )
        return {}
