"""Online, month-balanced reversal risk estimated on the opposite city pool."""

from collections import defaultdict
from datetime import date
from fractions import Fraction
from math import prod
from statistics import mean

from src.analysis.six_month.contracts import add_months

from . import city_resale_origintrace as trace
from .city_direction import direction
from .city_resale_edgeecho import match
from .city_resale_flatfill import history
from .city_resale_loadbridge import adverse
from .city_resale_votetwin import CLOCK


def state(previous, middle, current):
    a, b = direction(previous), direction(middle)
    h = direction(current["A"])
    if not a or not b or not h:
        return None
    return h, abs(current["A"]) <= 1, a != h, b != h, h * direction(current["N"]) < 0


def states(panel, stage, i):
    old, w = panel[stage]["windows"][i - 1 : i + 1]
    initial = stage == "initial"
    middle = panel["revision" if initial else "initial"]["windows"][i - int(initial)]
    if initial:
        match(w, middle)
    else:
        match(middle, old)
    x, y = (old, middle) if initial else (middle, w)
    if x["origin"] != y["origin"] or x["issued_on"] >= y["issued_on"]:
        raise ValueError("out-of-order release")
    return {
        k: state(
            old["cities"][k]["forecast_pct"]["A"],
            middle["cities"][k]["forecast_pct"]["A"],
            c["forecast_pct"],
        )
        for k, c in w["cities"].items()
    }


def ready(w, m, issued, cal):
    end = add_months(date.fromisoformat(w["origin"]).replace(day=1), 6)
    return end < m and cal[end][0] < issued


def learn(book, i, w, features, donors, cal, m, issued):
    if not ready(w, m, issued, cal):
        raise ValueError("immature origin")
    t = date.fromisoformat(w["origin"]).replace(day=1)
    months = [add_months(t, j) for j in range(1, 7)]
    if any(cal[q][0] >= issued for q in months):
        raise ValueError("unpublished observation")
    rows = defaultdict(list)
    for k in donors:
        key = features[k]
        if not key:
            continue
        h = key[0]
        ticks = [cal[q][1][k] for q in months]
        y = (prod(ticks) - 10**18) / 10**16
        if abs(w["cities"][k]["observed_pct"] - y) > 1e-10:
            raise ValueError("training label drift")
        hit = (h * direction(y) < 0, adverse(ticks, h) > 0)
        rows[key].append(hit)
        rows[key[:2]].append(hit)
    for k, pairs in rows.items():
        book[k].append(
            (i, *(Fraction(sum(v), len(v)) for v in zip(*pairs, strict=True)))
        )


def stable(rows):
    if len(rows) < 7:
        return False
    # O(n) over nonempty months. Include partial windows straddling either edge.
    by_i = {i: 2 * x - 1 for i, x, _ in rows}
    balance = sum(by_i.values())
    left = len(rows)
    for i in range(rows[0][0], rows[-1][0] + 12):
        if i - 12 in by_i:
            balance += by_i[i - 12]
            left += 1
        if i in by_i:
            balance -= by_i[i]
            left -= 1
        if left < 6 or balance <= 0:
            return False
    return True


def estimate(book, key):
    simple = book[key[:2]]
    if len(simple) < 6:
        return None
    rows = book[key]
    base = mean(v for _, v, _ in simple)
    rate = mean(v for _, v, _ in rows) if len(rows) >= 6 else None
    flags = ""
    if rate is not None and rate > Fraction(1, 2):
        flags = ("P" if stable(rows) else "") + "B"
        if 2 * sum(x for _, _, x in rows) > len(rows):
            flags += "D"
    if base > Fraction(1, 2):
        flags += "C"
    return {
        "actions": flags,
        "base": base,
        "rate": rate,
        "months": len(rows),
        "simple_months": len(simple),
        "last": rows[-1][0] if rows else None,
    }


def replay(panel, stage, cal):
    g = panel[stage]
    groups = g["groups"]
    models = {}
    for name, source in (("joint", "market16"), ("market16", "donors")):
        members, donors = set(groups[name]), set(groups[source])
        if donors & (members | set(groups["primary"]) | set(groups["external"])):
            raise ValueError("unpermitted donor")
        models[name] = (members, donors, defaultdict(list))
    tape, archive = [], {}
    cursor = 20
    for i, w in enumerate(g["windows"]):
        m = history(cal, w, 2 if stage == "initial" else 1)[-1]
        at = date.fromisoformat(w["issued_on"])
        preds = {}
        if i >= 20:
            archive[i] = states(panel, stage, i)
            while cursor < i and ready(g["windows"][cursor], m, at, cal):
                for _, donors, book in models.values():
                    learn(
                        book,
                        cursor,
                        g["windows"][cursor],
                        archive[cursor],
                        donors,
                        cal,
                        m,
                        at,
                    )
                cursor += 1
            for members, _, book in models.values():
                cache = {}
                for city in sorted(members):
                    key = archive[i][city]
                    if not key:
                        continue
                    if key not in cache:
                        cache[key] = estimate(book, key)
                    if cache[key]:
                        preds[city] = cache[key]
        cells = {}
        for k, c in w["cities"].items():
            p = preds.get(k)
            info = {"actions": p["actions"]} if p and p["actions"] else None
            cells[k] = dict(trace.apply(c, info), risk=p)
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "cities": cells,
                "last": cursor - 1 if cursor > 20 else None,
            }
        )
    return tape
