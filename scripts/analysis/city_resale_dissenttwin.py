"""Hold the electorate and city-month fixed while replacing only the target's call."""

from collections import Counter
from datetime import date
from math import prod
from statistics import mean

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_direction_metrics import scores
from .city_resale_flatfill import history
from .city_resale_tailturn import POOLS
from .city_resale_votetwin import CLOCK


def starts(dates, support, k):
    """Direct backwards run-length; no target forecasts enter the clock."""
    for i in range(len(dates) - 1, -1, -1):
        if k not in support[i]:
            return dates[i + 1][:7] if 1 <= len(dates) - 1 - i <= 3 else None
    return None


def consensus(cities, pools):
    down = {k for k, c in cities.items() if c["forecast_sign"]["J"] < 0}
    return {
        k
        for k in cities
        if all(2 * len((p - {k}) & down) > len(p - {k}) for p in pools)
    }


def cell(c, twin, early):
    base = c["forecast_pct"]
    f = {"A": base["A"], "L": base["L"], "T": twin["forecast_pct"]["T"]}
    if any(c[x] != twin[x] for x in ("observed_pct", "observed_sign")) or any(
        base[a] != twin["forecast_pct"][a] for a in "NL"
    ):
        raise ValueError("unmatched twin or outcome")
    for a in "ALT":
        v = f[a]
        move = early and v > 0 and (a != "A" or base["A"] == base["J"])
        f[a + "1"] = -v / 2 if move else v
    return {
        "forecast_pct": f,
        "forecast_sign": {k: direction(v) for k, v in f.items()},
        "observed_pct": c["observed_pct"],
        "observed_sign": c["observed_sign"],
        "start": early,
    }


def replay(g, twin, lag, cal):
    if g["groups"] != twin["groups"]:
        raise ValueError("different groups")
    pools = [set(g["groups"][key]) for key in POOLS]
    dates, support, tape = [], [], []
    for i, (w, v) in enumerate(zip(g["windows"], twin["windows"], strict=True)):
        history(cal, w, lag)
        t = date.fromisoformat(w["origin"])
        if (
            t != add_months(date(2011, 10, 12), i)
            or any(w[x] != v[x] for x in CLOCK)
            or w["cities"].keys() != v["cities"].keys()
        ):
            raise ValueError("unmatched clocks or rows")
        if i >= 19:
            dates.append(w["origin"])
            support.append(consensus(w["cities"], pools))
        cells = {}
        for k, c in w["cities"].items():
            y = (
                prod(cal[add_months(t.replace(day=1), j)][1][k] for j in range(1, 7))
                - 10**18
            ) / 10**16
            if abs(y - c["observed_pct"]) > 1e-10 or direction(y) != c["observed_sign"]:
                raise ValueError("target mismatch")
            r = cell(c, v["cities"][k], starts(dates, support, k))
            f = r["forecast_pct"]
            if k in pools[1] and f["L"] != f["T"]:
                raise ValueError("unexpected full-model control")
            cells[k] = r
        tape.append({"origin": w["origin"], "cities": cells})
    return tape


def contribution(c, a):
    f = c["forecast_sign"]
    return int(f[a + "1"] == c["observed_sign"]) - int(f[a] == c["observed_sign"])


def decomposition(early):
    counts: Counter[str] = Counter()
    gains: Counter[str] = Counter()
    for c in early:
        key = "".join(a for a in "LT" if c["forecast_sign"][a] > 0) or "neither"
        counts[key] += 1
        gains[key] -= c["observed_sign"]
    return {
        k: [counts[k], gains[k] if k != "neither" else 0]
        for k in ("L", "T", "LT", "neither")
    }


def summarize(seq, keys):
    rows = [w["cities"][k] for w in seq for k in keys]
    early = [c for c in rows if c["start"]]
    parts = decomposition(early)
    result = {"n": len(rows), "early": len(early), "parts": parts}
    for a in "ALT":
        b, p = (scores(rows, key) for key in (a, a + "1"))
        changes = [
            c
            for c in early
            if c["forecast_pct"][a] > 0 and c["forecast_pct"][a + "1"] < 0
        ]
        net = p["hits"] - b["hits"]
        event: Counter[str] = Counter()
        for c in changes:
            event[c["start"]] += contribution(c, a)
        if (
            sum(event.values()) != net
            or b["directional_n"] != p["directional_n"]
            or (a != "A" and parts[a][1] + parts["LT"][1] != net)
        ):
            raise ValueError("unmatched attribution")
        result[a] = {
            "base": b,
            "adjusted": p,
            "moves": len(changes),
            "net": net,
            "events": dict(event),
            "outside": sum(
                v for m, v in event.items() if m[:4] not in ("2014", "2021")
            ),
        }
    return result


def gap(seq, groups):
    # Same issue, equal month weight, including all early cells (not only bulls).
    monthly = []
    for w in seq:
        left, right = (
            [w["cities"][k] for k in groups[key] if w["cities"][k]["start"]]
            for key in POOLS
        )
        if left and right:
            monthly.append(
                {
                    "origin": w["origin"],
                    "other": mean(contribution(c, "T") for c in right),
                    "full": mean(contribution(c, "L") for c in left),
                    "simple": mean(contribution(c, "T") for c in left),
                }
            )
    return {
        "months": monthly,
        **{
            a: mean(m["other"] - m[a] for m in monthly) if monthly else None
            for a in ("full", "simple")
        },
    }
