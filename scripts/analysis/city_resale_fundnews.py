"""Identify the funding news actually arriving between calls for one target."""

from collections import Counter, defaultdict
from datetime import date

from src.analysis.six_month.contracts import add_months

from . import city_resale_flowkernel as flow
from . import city_resale_fundrotation as prior
from .city_direction import direction
from .city_fold_harness import project

ARMS = prior.ARMS
PAIRS = prior.PAIRS


def snapshot(w, info):
    return {
        "issued": info["issued_on"],
        "month": info["reference_month"],
        "target": info["target_month"],
        "vote": next(iter(w["cities"].values()))["votes"]["B"],
        "calls": {k: c["forecast_pct"]["A"] for k, c in w["cities"].items()},
    }


def classify(first, now, buyer, cell):
    m = date.fromisoformat(first["month"] + "-01")
    if (
        first["issued"] >= now["issued"]
        or first["target"] != now["target"]
        or str(add_months(m, 1))[:7] != now["month"]
        or first["calls"].keys() != now["calls"].keys()
    ):
        raise ValueError("unmatched update")
    row = buyer.get(now["month"])
    if not row or row[0] >= now["issued"]:
        return "absent", 0, 0
    if row[0] <= first["issued"]:
        return "not_new", 0, 0
    if cell["rotation"] is None:
        status = "unusable"
    else:
        status = "active" if now["vote"] else "quiet"
    return status, now["vote"], cell["votes"]["C"] or 0


def decide(f, initial, ticks, new, pace, old):
    a = f["A"]
    p = dict.fromkeys(ARMS, a)
    p.update(N=f["N"], D=f["D"], C=f["C"])
    if direction(a) * direction(initial) != -1:
        return p
    price = any((x - 1000) * initial > 0 for x in ticks)
    rules = {
        "B": price and new * initial > 0,
        "Y": new * initial > 0,
        "P": price,
        "H": price and pace * initial > 0,
        "R": price and old * initial > 0,
    }
    value = direction(initial) * min(abs(initial), abs(a))
    p.update({arm: value for arm, yes in rules.items() if yes})
    return p


def audit(rows):
    out = flow.audit(rows)
    groups = defaultdict(Counter)
    months = Counter()
    gain = Counter()
    detail = {}
    for w in rows:
        t = w["origin"]
        cells = w["cities"]
        head = next(iter(cells.values()))
        if "news" not in head:
            continue
        status, new, pace, old = head["news"]
        months[status] += 1
        detail[t] = [status, new, pace, old]
        tags = set()
        for c in cells.values():
            i = direction(c["first_a"])
            f, y = c["forecast_sign"], c["observed_sign"]
            a = f["A"]
            labels = ["all"]
            if a * i < 0:
                labels.extend(["turn", "to_up" if a > 0 else "to_down"])
                labels.append(
                    "supports_old"
                    if new == i
                    else "supports_new"
                    if new == a
                    else "no_vote"
                )
                if old and not new:
                    labels.append("old_only")
            else:
                labels.append("same" if i == a else "coverage_change")
            for key in labels:
                tags.add(key)
                groups[key].update(
                    n=1,
                    initial=int(i == y),
                    updated=int(a == y),
                    initial_n=int(bool(i)),
                    updated_n=int(bool(a)),
                    net=int(a == y) - int(i == y),
                    change=int(f["B"] == y) - int(a == y),
                )
            if f["B"] != a:
                gain[t] += f["B"] * y
        for key in tags:
            groups[key]["months"] += 1
    out["news"] = {
        "groups": dict(groups),
        "months": months,
        "detail": detail,
        "drop_month": sum(gain.values()) - max([0, *gain.values()]),
    }
    return out


class Study:
    """Only store initial calls and as-issued signals; never cache outcomes."""

    ARMS = ARMS
    PAIRS = PAIRS
    audit = staticmethod(audit)

    def __init__(self):
        self.initial = {}
        self.stage = None

    def replay(self, windows, clock, book, ids, train):
        (stage, _, panels), (_, buyer, _) = book
        self.stage = stage
        key = (windows is panels["current"], tuple(sorted(ids)))
        rows = prior.replay(windows, clock, book, ids, train)
        if stage == "initial":
            if key in self.initial:
                raise ValueError("duplicate initial schedule")
            self.initial[key] = {}
        for w in rows:
            t = w["origin"]
            now = snapshot(w, clock[t])
            cells = w["cities"]
            if stage == "initial":
                first = self.initial[key][t] = now
                status, new, pace = "initial", 0, 0
            else:
                first = self.initial[key][t]
                status, new, pace = classify(
                    first, now, buyer, next(iter(cells.values()))
                )
            old = first["vote"]
            for k, c in cells.items():
                a = first["calls"][k]
                p = decide(c["forecast_pct"], a, c["ticks"], new, pace, old)
                cells[k] = {
                    **project(c, p),
                    "news": (status, new, pace, old),
                    "first_a": a,
                }
        return rows

    def extra_checks(self, stats, transfer, checks):
        if self.stage == "initial":
            for g in (stats | transfer).values():
                for period in ("all", "recent"):
                    z = g[period]
                    if z["scores"]["A"] != z["scores"]["B"]:
                        raise ValueError("changed initial call")
            return {"unchanged_initial_only": True}
        flow.extra_checks(stats, transfer, checks)
        for name, g in (("main", stats["joint"]), ("extra", transfer["market16"])):
            z = g["all"]
            checks.pop(name + "_static")
            checks[name + "_without_month"] = z["audit"]["news"]["drop_month"] > 0
            checks[name + "_controls"] = (
                min(z["pairs"]["B-" + arm]["net"] for arm in "CYPHR") > 0
            )
        return {}
