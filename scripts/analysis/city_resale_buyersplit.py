"""Compare simultaneous registration growth and relative resale strength."""

from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction
from itertools import product

from . import city_resale_dualorigin as union
from . import city_resale_relativedraw as draw
from . import city_resale_twinyear as yearly
from .city_fold_harness import project
from .city_resale_offerlead import watch
from .city_resale_turncommon import collect
from .city_reversal_metrics import paired

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS
extra_checks = draw.extra_checks


def interval(pairs):
    def ratio(ends, offset):
        areas = [2 * v[0] + s for v, s in zip(pairs, ends, strict=True)]
        prior = sum(
            Fraction(a * 200, 200 + 2 * v[1] + offset)
            for v, a in zip(pairs, areas, strict=True)
        )
        return sum(areas) / prior

    ends = list(product((-1, 1), repeat=len(pairs)))
    return min(ratio(e, -1) for e in ends), max(ratio(e, 1) for e in ends)


def signal(weeks):
    if 0 not in weeks or len(weeks) < 3:
        return None
    resale, new = zip(*weeks.values(), strict=True)
    lo, hi = interval(resale)
    a, b = interval(new)
    return (
        int(lo > 1) - int(hi < 1),
        int(a > 1) - int(b < 1),
        int(lo > b) - int(hi < a),
    )


def series(rows, anchors):
    out = {}
    coverage = Counter()
    for month, anchor in anchors.items():
        t = month + "-12"
        if str(rows[anchor["code"]]["ready"]) != anchor["public"]:
            raise ValueError("unmatched anchor")
        batch = collect(rows, anchor["code"], date.fromisoformat(t))
        out[t] = {}
        for city, weeks in batch.items():
            coverage[str(len(weeks))] += 1
            q = signal(weeks)
            if q is not None:
                out[t][city] = q
    return out, dict(coverage)


def decide(f, obs, on):
    a = f["B"]
    p = dict.fromkeys(ARMS, a)
    p.update(N=f["N"], D=f["D"])
    if obs and a < 0:
        r, n, s = obs
        if r > 0 and n > 0 and s > 0:
            p["R"] = -a / 2
        if on and r > 0:
            p.update(B=p["R"], H=-a / 2)
            if n > 0:
                p["C"] = -a / 2
            if s > 0:
                p["Y"] = -a / 2
            if n < 0:
                p["P"] = -a / 2
    return p


def replay(windows, clock, book, ids, train):
    data, (base, values) = book
    out = []
    for w in union.replay(windows, clock, (data, base), ids, train):
        t = w["origin"]
        obs = values.get(t, {})
        shortlist = watch(w["cities"], base[0][0], clock[t]) if obs else set()
        cells = {}
        for k, c in w["cities"].items():
            f = decide(c["forecast_pct"], obs.get(k), k in shortlist)
            cells[k] = {**project(c, f), "pair": obs.get(k), "on": k in shortlist}
        out.append({"origin": t, "cities": cells})
    return out


def review(rows, drop):
    groups = defaultdict(Counter)
    expected = Fraction()
    years = defaultdict(int)
    monthly = []
    last = {}
    spaced = []
    chosen = []
    events = []
    for i, w in enumerate(rows):
        t = w["origin"]
        pool = []
        selected = []
        for k, c in w["cities"].items():
            if k in drop or not c.get("pair"):
                continue
            tag = "".join({-1: "-", 0: "0", 1: "+"}[v] for v in c["pair"])
            up = c["observed_sign"] > 0
            groups[tag].update(
                n=1, up=int(up), watch=int(c["on"]), watch_up=int(c["on"] and up)
            )
            if c["on"]:
                pool.append(c)
            if c["forecast_sign"]["A"] != c["forecast_sign"]["B"]:
                selected.append(c)
                events.append([t, k, c["observed_sign"]])
                if k not in last or i - last[k] >= 6:
                    spaced.append(c)
                    last[k] = i
        if pool:
            expected += Fraction(
                len(selected) * sum(c["observed_sign"] for c in pool), len(pool)
            )
        monthly.append(paired(selected, "B", "A")["net"])
        years[t[:4]] += monthly[-1]
        chosen.extend(selected)
    return {
        "groups": {k: dict(v) for k, v in groups.items()},
        "events": events,
        "chosen": paired(chosen, "B", "A"),
        "spaced": paired(spaced, "B", "A"),
        "without_two": sum(sorted(years.values())[:-2]),
        "expected": str(expected),
        "without_half": sum(monthly)
        - max([0] + [sum(monthly[i : i + 6]) for i in range(len(rows) - 5)]),
    }


def audit(rows):
    return {
        **yearly.audit(rows),
        "screen": {
            "all": review(rows, set()),
            "outside": review(rows, {"北京", "深圳"}),
            "late": review([w for w in rows if w["origin"] >= "2023-09"], set()),
        },
    }
