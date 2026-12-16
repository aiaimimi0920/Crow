"""Paired intraday votes and a separate, month-preserving geographic placebo."""

from bisect import bisect_left
from datetime import date, timedelta
from statistics import fmean

from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK

LEAD = {"北京", "太原", "杭州", "南京", "苏州", "无锡", "南昌"}
LISTED = LEAD | {"天津", "郑州", "成都", "武汉", "长沙", "青岛", "南宁", "上海"}
DISCLOSED = "2018-08-30"


def signal(data, days, issued, delay):
    if issued > days[-1]:
        raise ValueError("review market coverage")
    end = bisect_left(days, str(date.fromisoformat(issued) - timedelta(days=delay)))
    if end < 21 or days[end - 21] <= DISCLOSED:
        return None
    window = days[end - 21 : end]
    a, b = (data[k]["cents"] for k in ("sz000560", "sz002285"))
    if any(d not in a or d not in b for d in window):
        return None
    rel, own = [0] * 3, [0] * 3
    for i, d in enumerate(window):
        x, y = a[d]
        u, v = b[d]
        rel[i // 7] += direction(y * u - x * v)
        own[i // 7] += direction(y - x)
    return {"start": window[0], "last": window[-1], "relative": rel, "own": own}


def decide(k, h, tick, q):
    if not q or h * (tick - 1000) >= 0:
        return ""
    r = q["relative"]
    both = h * sum(r) < 0 and h * r[-1] < 0
    full = both and h * sum(q["own"]) < 0
    tests = (
        k in LEAD and full,
        k in LEAD and both,
        k in LISTED and full,
        k not in LISTED and full,
    )
    return "".join(a for a, yes in zip("PBCD", tests, strict=True) if yes)


def replay(g, cal, lag, data, days, delay):
    tape = []
    for w in g["windows"]:
        m = history(cal, w, lag)[-1]
        q = signal(data, days, w["issued_on"], delay)
        rows = {}
        for k, c in w["cities"].items():
            flags = decide(k, c["forecast_sign"]["A"], cal[m][1][k], q)
            if flags:
                rows[k] = {"actions": flags}
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
                "quotes": q,
            }
        )
    return tape


def pairs(w, groups):
    cities = w["cities"]
    a = {k: c["forecast_pct"]["A"] for k, c in cities.items()}

    def metrics(k):
        c = cities[k]
        return c["observed_pct"], c["observed_pct"] - a[k], c["observed_sign"]

    result = {}
    for k in sorted(LEAD.intersection(cities)):
        pool = groups["joint" if k in groups["joint"] else "market16"]
        ranks = sorted(
            (abs(a[k] - a[j]), j) for j in pool if j not in LISTED and a[k] * a[j] > 0
        )
        if len(ranks) < 3:
            continue
        peers = [j for _, j in ranks[:3]]
        cols = zip(*(metrics(j) for j in peers), strict=True)
        gap = [x - fmean(col) for x, col in zip(metrics(k), cols, strict=True)]
        result[k] = {"peers": peers, "gap": gap}
    return result


def shift_test(signs, gaps):
    n = len(signs)
    results = []
    for offset in range(n):
        rows = [
            [s * x for x in gap]
            for s, gap in zip(signs[offset:] + signs[:offset], gaps, strict=True)
            if s is not None and gap
        ]
        if not rows:
            raise ValueError("empty geographic comparison")
        results.append([fmean(col) for col in zip(*rows, strict=True)])
    return {
        "n": sum(
            s is not None and bool(gap) for s, gap in zip(signs, gaps, strict=True)
        ),
        "mean": results[0],
        "total": n,
        "at_least": [
            sum(v[i] >= x - 1e-12 for v in results) for i, x in enumerate(results[0])
        ],
    }


def audit(tape, groups):
    seen = [i for i, w in enumerate(tape) if w["quotes"]]
    if not seen:
        raise ValueError("no quoted windows")
    months = tape[seen[0] :]
    matched = {w["origin"]: pairs(w, groups) for w in months}
    comparison = {}
    for period, start in (("all", "2018"), ("late", "2022")):
        comparison[period] = {}
        for name, keys in (
            ("leaders", LEAD),
            ("beijing", {"北京"}),
            ("others", LEAD - {"北京"}),
        ):
            signs, gaps = [], []
            for w in months:
                if w["origin"] < start:
                    continue
                q = w["quotes"]
                signs.append(direction(sum(q["relative"])) if q else None)
                rows = [v["gap"] for k, v in matched[w["origin"]].items() if k in keys]
                gaps.append([fmean(col) for col in zip(*rows, strict=True)])
            comparison[period][name] = shift_test(signs, gaps)
    return {
        "quotes": {w["origin"]: w["quotes"] for w in months},
        "matches": matched,
        "comparison": comparison,
    }
