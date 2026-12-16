"""Demand changes known on the issue date, scored separately from interest rates."""

from collections import Counter
from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_direction_metrics import hit, scores
from .city_resale_distill_score import separated
from .city_reversal_metrics import paired

ARMS = "PERGUB"


def current(table, origin, issued):
    t = date.fromisoformat(origin).replace(day=1)
    recent = [
        m for m, r in table.items() if r["by"] < issued and m >= add_months(t, -4)
    ]
    if not recent:
        return None
    m = max(recent)
    if m > t:
        raise ValueError("future survey")
    prior = table.get(add_months(m, -12))
    if not prior or prior["by"] >= issued:
        return None
    return table[m], prior


def signals(pair):
    if not pair:
        return dict.fromkeys("PERG", 0)
    (a, b), (c, d) = [r["ticks"] for r in pair]
    e, g = a - c, b - d
    out = {
        key: direction(v) if abs(v) > width else 0
        for key, v, width in (("E", e, 1), ("G", g, 1), ("R", e - g, 2))
    }
    out["P"] = out["E"] if out["E"] == out["R"] else 0
    return out


def predict(leader, previous, tick, views):
    sign = direction(leader)
    switch = sign * direction(previous) < 0
    use = {a: switch and views[a] == -sign for a in "PERG"}
    use.update(U=switch, B=sign * direction(tick - 1000) < 0 and views["P"] == -sign)
    return {a: -leader / 2 if need else leader for a, need in use.items()}


def replay(rows, table):
    seq = []
    prior: dict[str, float] = {}
    seen = set()
    for w in rows:
        pair = current(table, w["origin"], w["issued_on"])
        views = signals(pair)
        fresh = bool(pair and pair[0]["q"] not in seen)
        if pair:
            seen.add(pair[0]["q"])
        cells = {}
        for k, c in w["cities"].items():
            f = {a: c["forecast_pct"][a] for a in "NL"}
            f.update(predict(f["L"], prior.get(k, 0), c["tick"], views))
            signs = {a: direction(v) for a, v in f.items()}
            if len(set(map(bool, signs.values()))) != 1:
                raise ValueError("coverage drift")
            cells[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
                "observed_pct": c["observed_pct"],
                "observed_sign": c["observed_sign"],
            }
        prior = {k: c["forecast_pct"]["L"] for k, c in cells.items()}
        seq.append(
            {
                "origin": w["origin"],
                "issued_on": w["issued_on"],
                "survey": pair,
                "first": fresh,
                "signal": views,
                "cities": cells,
            }
        )
    return seq


def summary(seq):
    rows = [c for w in seq for c in w["cities"].values()]
    return {
        "n": len(rows),
        "months": len(seq),
        "scores": {a: scores(rows, a) for a in "NL" + ARMS},
        "pairs": {a: paired(rows, a, "L") for a in ARMS},
    }


def stress(seq):
    exposure: Counter[str] = Counter()
    changes = []
    fresh = []
    others = []
    for w in seq:
        for city, c in w["cities"].items():
            if c["forecast_sign"]["P"] == c["forecast_sign"]["L"]:
                continue
            changes.append(c)
            if city != "北京":
                others.append(c)
            if w["first"]:
                fresh.append(c)
            for r in w["survey"]:
                exposure[r["q"]] += int(hit(c, "P")) - int(hit(c, "L"))
    return {
        "spaced": separated(seq, "P"),
        "without_bj": paired(others, "P", "L"),
        "first": paired(fresh, "P", "L"),
        "by_report": dict(exposure),
        "without_report": paired(changes, "P", "L")["net"]
        - max([0, *exposure.values()]),
    }


def report(seq, members, baseline):
    tape = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in seq]
    valid = [w for w in tape if w["survey"]]
    if not valid:
        raise ValueError("no paired survey")
    z = {
        "all": summary(tape),
        "recent": summary(tape[-70:]),
        "available": summary(valid),
        "first": summary([w for w in valid if w["first"]]),
        "stress": stress(tape),
    }
    for tag in ("all", "recent"):
        for a in "NL":
            if z[tag]["scores"][a] != baseline[tag]["scores"][a]:
                raise ValueError("benchmark drift")
    return z


def passes(z, core):
    if not core:
        return z["all"]["pairs"]["P"]["net"] > 0
    for tag in ("all", "recent", "available"):
        r = z[tag]["scores"]
        if any(
            r["P"]["hits"] <= r[a]["hits"] or r["P"]["mae_pp"] > r[a]["mae_pp"]
            for a in "NL"
        ):
            return False
    h = z["stress"]
    f = z["all"]["scores"]
    return min(
        h["spaced"]["net"], h["without_report"], h["without_bj"]["net"]
    ) > 0 and all(f["P"]["hits"] > f[a]["hits"] for a in "ERGUB")
