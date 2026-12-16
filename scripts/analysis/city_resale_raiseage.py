"""Age only the disagreement already observed in a city's original calls."""

from datetime import date
from math import fsum

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_direction_metrics import error, hit

ARMS = "PTDSFHBOW"


def predict(n, l, previous, leader):
    a, b = direction(n), direction(l)
    side = b if a * b < 0 else 0
    age: int | None = 0
    old = 0
    if previous is not None:
        old = direction(previous["forecast_pct"]["L"])
    if side:
        if previous is None:
            age = None
        elif previous["side"] != side:
            age = 1
        else:
            last = previous["age"]
            age = None if last is None else last + 1
    first = side == 1 and age == 1
    down = side == -1 and age == 1
    restore = {
        "P": first,
        "T": side == 1 and age in (1, 2),
        "D": down,
        "S": first or down,
        "F": first and old < 0,
        "H": first and old > 0,
        "B": first and leader,
        "O": first and not leader,
    }
    f = {"N": n, "L": l, **{k: n if ok else l for k, ok in restore.items()}}
    f["W"] = previous["forecast_pct"]["L"] if old < 0 < b else l
    signs = {k: direction(x) for k, x in f.items()}
    if len(set(map(bool, signs.values()))) != 1 or (leader and b != 1):
        raise ValueError("coverage or B to L direction changed")
    return {
        "forecast_pct": f,
        "forecast_sign": signs,
        "age": age,
        "side": side,
        "previous": old,
        "leader": leader,
    }


def replay(windows, lag, ledger):
    active = {(r["origin"], r["city"]) for r in ledger if "L" in r["flags"]}
    tape: list[dict] = []
    for w in windows:
        t = date.fromisoformat(w["origin"])
        if (
            str(add_months(t, -lag))[:7] != w["reference_month"]
            or w["issued_on"] < w["origin"]
        ):
            raise ValueError("wrong forecast clock")
        if tape and (
            str(add_months(t, -1)) != tape[-1]["origin"]
            or tape[-1]["issued_on"] >= w["issued_on"]
        ):
            raise ValueError("missing or unavailable previous forecast")
        prev = tape[-1]["cities"] if tape else {}
        if prev.keys() - w["cities"].keys():
            raise ValueError("city history interrupted")
        cells = {}
        for k, r in w["cities"].items():
            key = (w["origin"], k)
            f = r["forecast_pct"]
            choice = predict(f["N"], f["L"], prev.get(k), key in active)
            active.discard(key)
            cells[k] = {
                **choice,
                "observed_pct": r["observed_pct"],
                "observed_sign": r["observed_sign"],
            }
        tape.append(
            {
                **{x: w[x] for x in ("origin", "reference_month", "issued_on")},
                "cities": cells,
            }
        )
    if active:
        raise ValueError("missing B to L action")
    return tape


def delta(c):
    return int(hit(c, "N")) - int(hit(c, "L"))


def upgrades(seq):
    return [
        (w["origin"], k, c)
        for w in seq
        for k, c in w["cities"].items()
        if c["side"] == 1 and c["age"] is not None
    ]


def benchmark(events):
    by_city: dict[str, list] = {}
    for _, k, c in events:
        by_city.setdefault(k, []).append(c)
    return fsum(
        sum(c["age"] == 1 for c in rows) * sum(map(delta, rows)) / len(rows)
        for rows in by_city.values()
    )


def sweep(events, n, longest):
    curve = []
    for wait in range(longest + 1):
        selected = [c for _, _, c in events if c["age"] <= wait]
        curve.append(
            {
                "wait": wait,
                "n": len(selected),
                "net": sum(map(delta, selected)),
                "mae_delta_pp": fsum(error(c, "N") - error(c, "L") for c in selected)
                / n,
            }
        )
    return curve


def by_age(events):
    out = {}
    for age in (1, 2, 3):
        rows = [c for _, _, c in events if min(c["age"], 3) == age]
        out[str(age) if age != 3 else "3+"] = {
            "n": len(rows),
            "L": sum(hit(c, "L") for c in rows),
            "N": sum(hit(c, "N") for c in rows),
            "leader": sum(c["leader"] for c in rows),
        }
    return out


def feasible(curves):
    full, recent = curves
    return {
        a["wait"]
        for a, b in zip(full, recent, strict=True)
        if a["net"] > 0
        and b["net"] >= 0
        and max(a["mae_delta_pp"], b["mae_delta_pp"]) <= 0
    }
