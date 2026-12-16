"""Cross-province outliers in a vintage with positive prior RMB flows."""

from fractions import Fraction
from itertools import combinations
from statistics import mean

from .city_direction import direction
from .city_resale_areaflow import REGION, latest
from .city_resale_flatfill import history

ARMS = "PWFABCDE"


def bracket(value, radius, base):
    if base <= 0:
        raise ValueError("nonpositive prior loan")
    values = [
        Fraction(2 * value + i * radius, 2 * base + j) for i in (-1, 1) for j in (-1, 1)
    ]
    return min(values), max(values)


def ratios(new, old):
    r, e, t, _ = new
    b, u, v, _ = old
    if b <= 0:
        return None
    diff = e + t - u - v
    bank = bracket(r, 1, b)
    trust = bracket(diff, 4, b)
    total = bracket(r + diff, 5, b)
    return (tuple(x - 1 for x in bank), trust, tuple(x - 1 for x in total))


def compare(x, y):
    return int(x[0] > y[1]) - int(x[1] < y[0])


def dominance(points, p, s):
    if points.get(p) is None:
        return None
    pool = [v for j, v in points.items() if j != p and v is not None]
    if len(pool) < 20:
        return None
    own = points[p]
    zero = (0, 0)

    def yes(row):
        return [s * compare(x, zero) for x in row[:2]]

    votes = [yes(v) for v in pool]
    gaps = [[s * compare(v[i], own[i]) for i in range(2)] for v in pool]
    return {
        "n": len(pool),
        "local": yes(own),
        "others": [sum(x[i] > 0 for x in votes) for i in range(2)],
        "ahead": sum(min(x) > 0 for x in gaps),
        "behind": sum(max(x) < 0 for x in gaps),
    }


def select(proof, used):
    if proof is None:
        return ""
    a = max(proof["local"]) < 0
    b = 2 * proof["ahead"] > proof["n"]
    d = a and 2 * min(proof["others"]) > proof["n"]
    p = b and d
    flags = (p, a and b and not proof["behind"], p and not used, a, b, a and b, d, True)
    return "".join(a for a, ok in zip(ARMS, flags, strict=True) if ok)


def index(series, m, prev):
    return {
        p: ratios(row, series[prev]["values"][p])
        for p, row in series[m]["values"].items()
    }


def replay(g, cal, lag, series):
    tape = []
    seen = set()
    panels: dict[str, dict] = {}
    for w in g["windows"]:
        m = history(cal, w, lag)[-1]
        credit = latest(series, w)
        if w["credit"] != credit:
            raise ValueError("different publication day")
        u = credit.get("month")
        if credit["state"] == "ok" and u not in panels:
            panels[u] = index(series, u, credit["prior"])
        cells = {}
        for k, r in w["cities"].items():
            f = {a: r["forecast_pct"][a] for a in "NLJ"}
            p = REGION[k]
            s = direction(f["J"])
            proof = None
            if (
                credit["state"] == "ok"
                and s
                and s
                == direction(f["L"])
                == direction(f["N"])
                == direction(cal[m][1][k] - 1000)
            ):
                proof = dominance(panels[u], p, s)
            flags = select(proof, (u, k) in seen)
            if "P" in flags:
                seen.add((u, k))
            f.update({a: -f["L"] / 2 if a in flags else f["J"] for a in ARMS})
            signs = {a: direction(x) for a, x in f.items()}
            if len(set(map(bool, signs.values()))) != 1:
                raise ValueError("changed coverage")
            cells[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
                "proof": proof,
                "observed_pct": r["observed_pct"],
                "observed_sign": r["observed_sign"],
            }
        tape.append(
            {
                **{x: w[x] for x in ("origin", "reference_month", "issued_on")},
                "credit": credit,
                "cities": cells,
            }
        )
    return tape, panels


def ranking(seq, panels):
    months = []
    for w in seq:
        cells = [
            (REGION[k], c) for k, c in w["cities"].items() if c["proof"] is not None
        ]
        n = credit = original = ties = 0
        for (p, c), (q, d) in combinations(cells, 2):
            s = c["observed_sign"]
            if (
                p == q
                or s * d["observed_sign"] != -1
                or c["forecast_sign"]["J"] != d["forecast_sign"]["J"]
            ):
                continue
            values = panels[w["credit"]["month"]]
            delta = compare(values[p][2], values[q][2])
            a = c["forecast_pct"]["J"]
            b = d["forecast_pct"]["J"]
            n += 1
            ties += int(delta == 0)
            credit += 1 + s * delta
            original += 1 + s * (int(a > b) - int(a < b))
        if n:
            months.append(
                {
                    "origin": w["origin"],
                    "n": n,
                    "ties": ties,
                    "credit": credit / (2 * n),
                    "J": original / (2 * n),
                }
            )
    return {
        "months": months,
        "n": sum(x["n"] for x in months),
        **{a: mean(x[a] for x in months) if months else None for a in ("credit", "J")},
    }
