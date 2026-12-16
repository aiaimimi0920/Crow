"""Disjoint quarterly rank test for every non-donor city, independent of bank data."""

from collections import Counter, deque
from datetime import date
from fractions import Fraction
from math import prod
from statistics import mean

from src.analysis.six_month.contracts import add_months

from .city_resale_bankjudge import learn, order
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_pathrisk import ready
from .city_resale_votetwin import CLOCK


def select(book, h, count):
    if len(book) != 36:
        return None
    ids = [t for t, rec in reversed(book) if h in rec]
    by = dict(book)
    selected = sorted(ids, key=lambda t: abs(by[t][h][0] - count))[:12]
    if len(selected) < 12:
        return None
    rows = [by[t][h] for t in selected]
    n = [v[0] for v in rows]
    return {
        "selected": selected,
        "count": count,
        "inside": min(n) <= count <= max(n),
        "rates": [str(mean(col)) for col in zip(*(v[1] for v in rows), strict=True)],
    }


def decide(h, value, peer, plan):
    r = Fraction(sum(order(value, v) for v in peer), len(peer))
    d, e = map(Fraction, plan["rates"][:2])
    p = d - h * r * e
    if not 0 <= p <= 1:
        raise ValueError("unbounded adjustment")
    direct = 2 * d > 1
    ranked = 2 * p > 1
    both = direct and ranked
    flags = (both and plan["inside"], both, ranked, direct)
    return {
        "actions": "".join(a for a, f in zip("PBCD", flags, strict=True) if f),
        "d": str(d),
        "p": str(p),
        "r": str(r),
        "inside": plan["inside"],
    }


def replay(g, cal, lag):
    donors = sorted(set(g["groups"]["donors"]) - {"兰州"})
    eligible = (set(g["groups"]["joint"]) | set(g["groups"]["market16"])) - set(donors)
    if (
        len(eligible) != 33
        or len(donors) != 35
        or not eligible.issuperset(g["groups"]["primary"])
    ):
        raise ValueError("incorrect partition")
    tape = []
    cursor = 19
    book = deque(maxlen=36)
    for i, w in enumerate(g["windows"]):
        months = history(cal, w, lag)
        m = months[-1]
        at = date.fromisoformat(w["issued_on"])
        while cursor < i and ready(tape[cursor], m, at, cal):
            old = tape[cursor]
            counts = Counter(old["calls"][k] for k in donors)
            records = {
                h: (counts[h], learn(old, donors, h, cal, m, at))
                for h in (-1, 1)
                if counts[h] >= 2
            }
            book.append((old["origin"], records))
            cursor += 1
        calls = {k: c["forecast_sign"]["A"] for k, c in w["cities"].items()}
        features = {
            k: [prod(cal[d][1][k] for d in months), c["forecast_pct"]["A"]]
            for k, c in w["cities"].items()
        }
        plans = {}
        rows = {}
        if len(book) == 36:
            for h in (-1, 1):
                peer = [features[k][0] for k in donors if calls[k] == h]
                plan = select(book, h, len(peer))
                if not plan:
                    continue
                plans[str(h)] = plan
                if len(peer) >= 2:
                    for k in sorted(eligible):
                        if calls[k] == h:
                            rows[k] = decide(h, features[k][0], peer, plan)
        cells = {k: apply(c, rows.get(k)) for k, c in w["cities"].items()}
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "cities": cells,
                "rows": rows,
                "calls": calls,
                "features": features,
                "full": len(book) == 36,
                "plans": plans,
            }
        )
    return tape, eligible


def compare(tape, prior, pool):
    for w in tape:
        t = w["origin"]
        for h, old in pool["months"][t].items():
            new = w["plans"][h]
            if (
                new["selected"] != old["P"]
                or new["count"] != old["count"]
                or new["rates"] != prior["rates"][t][h]
            ):
                raise ValueError("unmatched historical plan")


def audit(seq, keys, old):
    totals = {k: {"all": {}, "matched": {}, "new": {}} for k in ("early", "late")}
    by_city = Counter()
    by_month = Counter()
    for w in seq:
        t = w["origin"]
        at = date.fromisoformat(t).replace(day=1)
        for k in keys:
            h = w["calls"][k]
            if not h:
                continue
            y = w["cities"][k]["observed_sign"]
            r = w["rows"].get(k)
            inside = bool(r and r["inside"])
            flags = r["actions"] if r else ""
            levels = (
                True,
                w["full"],
                bool(r),
                inside,
                inside and "D" in flags,
                "P" in flags,
            )
            part = totals["early" if t < "2022-01" else "late"]
            for key in ("all", "matched" if k in old.get(t, {}) else "new"):
                for tag, ok in zip(
                    ("eligible", "full", "scored", "inside", "direct", "both"),
                    levels,
                    strict=True,
                ):
                    c = part[key].setdefault(tag, Counter())
                    if ok:
                        c["n"] += 1
                        c["possible"] += int(y == -h)
                        c["saved"] += int(y == -h and "P" in flags)
                        c["lost"] += int(y == h and "P" in flags)
            if "P" in flags:
                by_city[k] += -h * y
                for j in range(1, 7):
                    by_month[str(add_months(at, j))[:7]] += -h * y
    net = sum(by_city.values())
    return {
        "layers": totals,
        "by_city": dict(by_city),
        "drop_city": net - max([0, *by_city.values()]),
        "drop_target": net - max([0, *by_month.values()]),
    }
