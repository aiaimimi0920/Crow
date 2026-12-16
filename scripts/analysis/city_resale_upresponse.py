"""Upside response to improving prices in the other panel."""

from datetime import date
from fractions import Fraction

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_breadthquota import POOLS
from .city_resale_flatfill import history

ARMS = "PABCD"
ORDERS = "UESMJRX"


def signals(rows, members, other):
    if len(rows) != 28:
        raise ValueError("need 28 consecutive price months")
    pulse = [sum(row[k] - 1000 for k in other) for row in rows]

    def up(i):
        return pulse[i - 1] < 0 and pulse[i] > pulse[i - 1]

    rounds = [i for i in range(1, 25) if up(i)]
    values = {}
    for k in members:
        x = [max(row[k] - 1000, 0) for row in rows]
        u = sum(x[i] for i in rounds)
        s = sum(x[1:25])
        values[k] = {
            "U": u,
            "S": s,
            "E": 24 * u - len(rounds) * s,
            "M": rows[-1][k] - 1000,
            "improved": rows[-1][k] > rows[-2][k],
        }
    return {
        "periods": rounds,
        "ready": len(rounds) >= 3,
        "now": up(27),
        "values": values,
    }


def decide(info, calls):
    values = info["values"]
    keys = [k for k, v in values.items() if v["improved"] and calls[k] < 0]

    def first(order):
        if not (info["ready"] and info["now"] and keys):
            return None
        high = max(values[k][order] for k in keys)
        top = [k for k in keys if values[k][order] == high]
        return top[0] if len(top) == 1 and (order == "M" or high > 0) else None

    a = first("U")
    return {
        "P": a if a is not None and values[a]["E"] > 0 else None,
        "A": a,
        "B": first("E"),
        "C": first("S"),
        "D": first("M"),
    }


def plans(w, groups, cal, lag):
    m = history(cal, w, lag)[-1]
    months = [add_months(m, i) for i in range(-27, 1)]
    keys = set(groups["joint"]) | set(groups["market16"])
    if months[0] < min(cal) or not keys.issubset(cal[months[0]][1]):
        return {}
    if any(cal[i][0] > date.fromisoformat(w["issued_on"]) for i in months):
        raise ValueError("price not public yet")
    rows = [cal[i][1] for i in months]
    result = {}
    for tag, other in (POOLS, POOLS[::-1]):
        info = signals(rows, groups[tag], groups[other])
        calls = {k: w["cities"][k]["forecast_sign"]["J"] for k in groups[tag]}
        info["chosen"] = decide(info, calls)
        result[tag] = info
    return result


def convert(c, k, p):
    f = {a: c["forecast_pct"][a] for a in "NLJ"}
    f.update({a: -f["J"] / 2 if p and p["chosen"][a] == k else f["J"] for a in ARMS})
    signs = {a: direction(v) for a, v in f.items()}
    if len(set(map(bool, signs.values()))) != 1:
        raise ValueError("changed coverage")
    return {
        **{a: c[a] for a in ("observed_pct", "observed_sign", "rank")},
        "forecast_pct": f,
        "forecast_sign": signs,
    }


def replay(g, cal, lag):
    groups = g["groups"]
    tape = []
    for w in g["windows"]:
        p = plans(w, groups, cal, lag)
        cells = {
            k: convert(c, k, p.get("joint" if k in groups["joint"] else "market16"))
            for k, c in w["cities"].items()
        }
        tape.append({**w, "plans": p, "cities": cells})
    return tape


def capture(order, actual, seats):
    if seats == 0:
        return Fraction(0)
    if not 0 < seats <= len(order):
        raise ValueError("invalid seat count")
    cut = sorted(order.values(), reverse=True)[seats - 1]
    above = [k for k in order if order[k] > cut]
    tied = [k for k in order if order[k] == cut]
    return sum(actual[k] for k in above) + Fraction(
        (seats - len(above)) * sum(actual[k] for k in tied), len(tied)
    )


def audit(w, tag, members):
    cells = w["cities"]
    rows = {k: cells[k] for k in members if cells[k]["forecast_sign"]["J"]}
    info = w["plans"].get(tag)
    ready = bool(info and info["ready"])
    bears = (
        {k: c for k, c in rows.items() if c["forecast_sign"]["J"] < 0} if ready else {}
    )
    actual = {k: int(c["observed_sign"] > 0) for k, c in bears.items()}
    need = sum(c["observed_sign"] > 0 for c in rows.values()) - sum(
        c["forecast_sign"]["J"] > 0 for c in rows.values()
    )
    scores = {
        k: {**info["values"][k], "J": -abs(c["rank"]["J"]), "R": c["rank"]["P"], "X": 0}
        for k, c in bears.items()
    }
    out = {
        "origin": w["origin"],
        "ready": ready,
        "bears": len(bears),
        "rises": sum(actual.values()),
        "need": need,
    }
    for name, n in (
        ("one", int(bool(bears))),
        ("missing", max(need, 0) if ready else 0),
    ):
        out[name] = {
            "n": n,
            **{
                a: str(capture({k: v[a] for k, v in scores.items()}, actual, n))
                for a in ORDERS
            },
        }
    return out


def diagnose(tape, tag, members, parent):
    months = [audit(w, tag, members) for w in tape]
    tail = {}
    for rule in ("amplitude", "rank"):
        for side in (-1, 1):
            gains = [
                side * w["cities"][k]["observed_sign"]
                for w, r in zip(tape[-32:], parent[-32:], strict=True)
                if side * r[rule]["need"] > 0
                for k in r[rule]["selected"]
            ]
            tail[rule + str(side)] = {
                "n": len(gains),
                "correct": gains.count(1),
                "wrong": gains.count(-1),
            }
    out = {"months": months, "parent_tail": tail}
    for name, start in (("all", 0), ("recent", -70), ("tail", -32)):
        seq = months[start:]
        z = {a: sum(row[a] for row in seq) for a in ("ready", "bears", "rises")}
        for mode in ("one", "missing"):
            z[mode] = {
                "n": sum(row[mode]["n"] for row in seq),
                **{
                    a: float(sum(Fraction(row[mode][a]) for row in seq)) for a in ORDERS
                },
            }
        out[name] = z
    return out
