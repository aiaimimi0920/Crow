"""Separate relative drawdown from a change in the current price slope."""

from collections import defaultdict
from datetime import date
from fractions import Fraction
from math import prod

from . import city_resale_dualorigin as union
from . import city_resale_twinyear as yearly
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_upmass import history
from .city_resale_upturngate import whole
from .city_reversal_metrics import paired

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS


def discount(resale, new, count, margin=1):
    high = prod(2 * x + margin for x in resale[-count - 3 : -3])
    low = prod(2 * x - margin for x in new[-count - 3 : -3])
    return high < 2000**count, high < low


def choose(resale, new):
    a, b = discount(resale, new, 6)
    ready = all(t[-1] - t[-4] >= 2 for t in (resale, new))
    arms = {
        "B": a and b,
        "C": True,
        "Y": a,
        "P": b,
        "H": all(discount(resale, new, 12)),
        "R": all(discount(resale, new, 6, 0)),
    }
    return {k for k, v in arms.items() if v and ready}, f"{int(ready)}{int(a)}{int(b)}"


def shortlist(cells, pair, info):
    if info["origin"] < "2015-05":
        return {}
    m = date.fromisoformat(info["reference_month"] + "-01")
    at = info["issued_on"]
    resale = {
        k: prices(pair[0], m, k, 27, at)
        for k, c in cells.items()
        if c["forecast_sign"]["B"] < 0
    }
    watch = whole({k: history(v) for k, v in resale.items()}, 0, 16)
    return {k: (resale[k], prices(pair[1], m, k, 15, at)) for k in watch}


def replay(windows, clock, book, ids, train):
    _, (pair, _) = book
    out = []
    for w in union.replay(windows, clock, book, ids, train):
        t = w["origin"]
        market = shortlist(w["cities"], pair, clock[t])
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            p = dict.fromkeys(ARMS, f["B"])
            p.update(N=f["N"], D=f["D"])
            tag = None
            if k in market:
                arms, tag = choose(*market[k])
                p.update({a: -f["B"] / 2 for a in arms})
            cells[k] = {**project(c, p), "screen": tag}
        out.append({"origin": t, "cities": cells})
    return out


def review(rows, drop):
    groups = defaultdict(list)
    years = defaultdict(int)
    monthly = []
    last = {}
    spaced = []
    chosen = []
    events = []
    expected = Fraction()
    for i, w in enumerate(rows):
        t = w["origin"]
        bucket = []
        selected = []
        for k, c in w["cities"].items():
            if k in drop or not c.get("screen"):
                continue
            groups[c["screen"]].append(c)
            f = c["forecast_sign"]
            if f["C"] != f["A"]:
                bucket.append(c)
            if f["B"] != f["A"]:
                selected.append(c)
                events.append([t, k, c["observed_sign"]])
                if k not in last or i - last[k] >= 6:
                    spaced.append(c)
                    last[k] = i
        if bucket:
            expected += Fraction(
                len(selected) * paired(bucket, "C", "A")["net"], len(bucket)
            )
        monthly.append(paired(selected, "B", "A")["net"])
        years[t[:4]] += monthly[-1]
        chosen.extend(selected)
    return {
        "groups": {k: paired(v, "C", "A") for k, v in groups.items()},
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


def extra_checks(stats, transfer, checks):
    yearly.extra_checks(stats, transfer, checks)
    for name, g in (stats | transfer).items():
        v = g["all"]["pairs"]["B-A"]
        checks[name + "_increment"] = (
            v["net"] >= int(name in stats) and v["mae_delta_pp"] <= 0
        )
    z = stats["joint"]["all"]["audit"]["screen"]
    a = z["all"]
    checks["select"] = a["chosen"]["net"] > Fraction(a["expected"])
    checks["survives"] = (
        min(z["outside"]["chosen"]["net"], a["without_two"], a["without_half"]) > 0
    )
    return {}
