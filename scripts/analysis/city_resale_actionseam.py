"""Audit changes in forecast intervention value across adjacent six-month targets."""

from collections import Counter, defaultdict
from datetime import date

from src.analysis.six_month.contracts import add_months

from . import city_resale_pairlogit as prior
from .city_pmi_once import prices
from .city_resale_targetseam import label


def attribute(seq, sides, scores, arm):
    if len(seq) != 7:
        raise ValueError("seven prices required")
    e, er = label(seq[:-1])
    l, lr = label(seq[1:])
    mid = label(seq[1:-1])[0]
    both = label(seq)[0]
    first = (mid - e + l - both) / 2
    last = l - e - first
    a, b = sides
    u, v = scores
    ie, il = int(u[arm] > 0.5), int(v[arm] > 0.5)
    early, late = -a * e, -b * l
    value = (early + late) / 2
    swap_h = int(v["H"] + (u[arm] - u["H"]) > 0.5)
    swap_local = int(u["H"] + (v[arm] - v["H"]) > 0.5)
    h = (swap_h - ie + il - swap_local) / 2 if ie != il else 0
    switch = (il - ie) * value
    base = -(ie + il) * (b - a) * (e + l) / 4
    multiplier = -(ie + il) * (a + b) / 4
    gap = il * late - ie * early
    if gap != switch + base + multiplier * (first + last):
        raise ValueError("unbalanced action accounting")
    return (e, l), {
        "n": 1,
        "early": ie * early,
        "late": il * late,
        "gap": gap,
        "switch": switch,
        "common": h * value,
        "local": switch - h * value,
        "base": base,
        "exit": multiplier * first,
        "entry": multiplier * last,
        "robust": int(er and lr),
        "different_sign": int(a != b),
        "different_truth": int(e != l),
    }


def indexed(records, calls, side):
    out = {}
    for t, k, m, issued, y, p, *_ in records:
        a, truth = calls[t, k]
        if (
            (k, m) in out
            or not a
            or int(a * truth < 0) != y
            or add_months(date.fromisoformat(m + "-01"), side)
            != date.fromisoformat(t).replace(day=1)
        ):
            raise ValueError("inconsistent city price clock")
        out[k, m] = (t, issued, a, truth, p)
    return out


def unmatched(only, rows, arm):
    gains = [-a * y for key in only for _, _, a, y, p in [rows[key]] if p[arm] > 0.5]
    return {"n": len(only), "actions": len(gains), "net": sum(gains)}


def panel(e, l, cal, arm):
    tags = defaultdict(Counter)
    months = defaultdict(Counter)
    shared = e.keys() & l.keys()
    for key in sorted(shared):
        k, m = key
        t, issued, a, y, u = e[key]
        _, later, b, z, v = l[key]
        if issued >= later:
            raise ValueError("unordered release")
        ie, il = u[arm] > 0.5, v[arm] > 0.5
        end = add_months(date.fromisoformat(m + "-01"), 8)
        labels, parts = attribute(prices(cal, end, k, 7), (a, b), (u, v), arm)
        if labels != (y, z):
            raise ValueError("different six-month direction")
        if not (ie or il):
            continue
        tags["all"].update(parts)
        tags["both" if ie and il else "early" if ie else "late"].update(parts)
        if parts["robust"]:
            tags["stable"].update(parts)
        if t[:4] != "2021":
            tags["without_2021"].update(parts)
        months[m].update(parts)
    removed = max(months, key=lambda m: abs(months[m]["gap"]), default=None)
    values = tags["all"]
    return {
        "paired": len(shared),
        "groups": dict(tags),
        "months": dict(months),
        "removed": removed,
        "drop_month": values["gap"] - (months[removed]["gap"] if removed else 0),
        "early_only": unmatched(e.keys() - shared, e, arm),
        "late_only": unmatched(l.keys() - shared, l, arm),
    }


class Study(prior.Study):
    def __init__(self, books):
        super().__init__(books)
        self.calls = {}

    def replay(self, windows, clock, book, ids, train):
        rows = super().replay(windows, clock, book, ids, train)
        stage, _, context = book[0]
        name = "market" + str(len(ids)) if windows is context["current"] else "joint"
        self.calls[stage, name] = {
            (w["origin"], k): (c["forecast_sign"]["A"], c["observed_sign"])
            for w in rows
            for k, c in w["cities"].items()
        }
        return rows

    def attribute(self, result, parent, books):
        prior.reconcile(result, parent, books)
        out = {}
        for section in ("results", "transfer"):
            for name in result["initial"][section]:
                scope = name if section == "transfer" else "joint"
                sets = []
                nets = []
                for side, stage in enumerate(("revision", "initial"), 1):
                    now = result[stage][section][name]["all"]
                    records = now["audit"]["odds"]["records"]
                    sets.append(indexed(records, self.calls[stage, scope], side))
                    hits = now["scores"]
                    nets.append({a: hits[a]["hits"] - hits["A"]["hits"] for a in "BPH"})
                out[name] = {}
                for arm in "BPH":
                    analysis = panel(*sets, books[int(name == "market16")], arm)
                    for tag, net in zip(("early", "late"), nets, strict=True):
                        if (
                            analysis["groups"]["all"].get(tag, 0)
                            + analysis[tag + "_only"]["net"]
                            != net[arm]
                        ):
                            raise ValueError("unreconciled intervention")
                    out[name][arm] = analysis
        return out
