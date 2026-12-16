"""Separate early funding corrections from last month's same-price intervention."""

from collections import Counter, defaultdict
from statistics import mean

from . import city_resale_flowrelay as flow
from . import city_resale_twinyear as yearly
from .city_direction import direction
from .city_fold_harness import project
from .city_resale_flowanchor import revisions
from .city_reversal_metrics import paired

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS


def combine(d, a, old, prior):
    p = dict.fromkeys(ARMS, d)
    p["A"] = a
    if (
        old
        and direction(old["B"]) * direction(old["N"]) == -1
        and direction(old["B"]) * direction(d) == -1
    ):
        if old["B"] != prior:
            raise ValueError("unmatched prior forecast")
        p["C"] = direction(prior) * min(abs(prior), abs(d))
    if a == d and p["C"] == d:
        return p, None
    if a != d and p["C"] != d:
        tag = "both"
        v = min((a, p["C"]), key=abs)
        p["Y"] = v
    elif a != d:
        tag = "fund"
        p["P"] = v = a
    else:
        tag = "price"
        p["H"] = v = p["C"]
    p.update(B=v, R=direction(v) * min(abs(d), abs(prior)))
    return p, tag


def replay(windows, clock, book, ids, train):
    data, (pair, _) = book
    old = revisions(windows, data, pair, ids, train)
    out = []
    prev = {}
    for w in flow.replay(windows, clock, book, ids, train):
        t = w["origin"]
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            p = dict.fromkeys(ARMS, f["D"])
            p.update(N=f["N"])
            tag = None
            if t in old:
                p, tag = combine(f["D"], f["B"], old[t][k]["forecast_pct"], prev[k])
            cells[k] = {**project(c, p), "source_pair": tag}
        prev = {k: c["forecast_pct"]["N"] for k, c in w["cities"].items()}
        out.append({"origin": t, "cities": cells})
    return out


def stability(rows, arm):
    months = []
    for w in rows:
        changed = [
            c
            for c in w["cities"].values()
            if c["forecast_sign"]["B"] != c["forecast_sign"][arm]
        ]
        months.append(paired(changed, "B", arm))
    rates = [r["net"] / r["n"] for r in months if r["n"]]
    net = [r["net"] for r in months]
    return {
        "without_year": sum(net)
        - max([0] + [sum(net[i : i + 12]) for i in range(len(net) - 11)]),
        "months": len(rates),
        "average": mean(rates) if rates else None,
    }


def audit(rows):
    groups = defaultdict(list)
    for w in rows:
        for c in w["cities"].values():
            tag = c.get("source_pair")
            if tag:
                groups[tag].append(c)
                if w["origin"] >= "2023-09":
                    groups["late_" + tag].append(c)
    return {
        **yearly.audit(rows),
        "parts": {k: paired(cs, "B", "D") for k, cs in groups.items()},
        "marginal": {a: stability(rows, a) for a in "DAC"},
    }


def extra_checks(stats, transfer, checks):
    yearly.extra_checks(stats, transfer, checks)
    return {}


def match(a, b, main, simple):
    def index(rows):
        return {
            (w["origin"], k): (direction(c["forecast_pct"]["N"]), c["observed_sign"])
            for w in rows
            for k, c in w["cities"].items()
        }

    left, right = index(main), index(simple)
    if left.keys() != right.keys() or any(v[1] != right[k][1] for k, v in left.items()):
        raise ValueError("different comparison targets")
    hits = defaultdict(Counter)
    for k in sorted(a | b):
        x, y = left[k]
        z = right[k][0]
        if k in a and k in b:
            tag = "same" if x == z else "opposite"
        else:
            tag = ("main" if k in a else "simple") + {
                0: "_zero",
                1: "_alone",
                -1: "_catchup",
            }[x * z]
        hits[tag].update(
            n=1, main=-x * y if k in a else 0, simple=-z * y if k in b else 0
        )
    return {k: dict(v) for k, v in hits.items()}


def reconcile(initial, main, simple):
    z = initial["results"]["joint"]["all"]
    other = initial["transfer"]["market52"]["all"]

    def actions(v):
        return {(t, k) for t, _, k, _ in v["audit"]["events"]}

    matched = match(actions(z), actions(other), main, simple)
    for name, v in (("main", z), ("simple", other)):
        if sum(r[name] for r in matched.values()) != v["pairs"]["B-D"]["net"]:
            raise ValueError("unmatched action totals")
    for a, q in z["audit"]["marginal"].items():
        pair = z["pairs"]["B-" + a]
        initial["checks"]["union_vs_" + a] = (
            pair["net"] > 0
            and pair["mae_delta_pp"] <= 0
            and q["without_year"] > 0
            and q["average"] > 0
        )
    initial["alignment"] = matched
