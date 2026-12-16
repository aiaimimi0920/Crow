"""Is an apparently rebounding city still losing ground to the same peers?"""

from datetime import date
from fractions import Fraction
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_era import MAIN, PEERS, labels, local
from .city_resale_flatfill import history
from .city_reversal_metrics import paired

ARMS = "PABCD"


def combine(early, books, cal):
    table = early.copy()
    for b in books:
        for m, row in b.items():
            day, values = table.setdefault(
                m, (date.fromisoformat(row["public_by_day"]), {})
            )
            if str(day) != row["public_by_day"] or set(values).intersection(
                row["ticks"]
            ):
                raise ValueError("duplicate or misdated prices")
            values.update({k: v[1] for k, v in row["ticks"].items()})
    for m, (at, values) in table.items():
        if (
            at != cal[m][0]
            or values.keys() != cal[m][1].keys()
            or any(type(v) is not int or v <= 0 for v in values.values())
        ):
            raise ValueError("unmatched annual and monthly prices")
    return table


def band(y, old, ticks):
    if len(ticks) != 3:
        raise ValueError("incomplete quarter")
    return (
        (2 * y - 1, 2 * y + 1),
        (Fraction(2 * y - 1, 2 * old + 1), Fraction(2 * y + 1, 2 * old - 1)),
        tuple(prod(2 * v + s for v in ticks) for s in (-1, 1)),
    )


def panel(table, cal, months, members, day):
    m = months[-1]
    prev = add_months(m, -3)
    if prev not in table or not set(members) <= table[prev][1].keys():
        return {}
    if max(table[m][0], table[prev][0], *(cal[u][0] for u in months)) > day:
        raise ValueError("future source")
    return {
        k: band(table[m][1][k], table[prev][1][k], [cal[u][1][k] for u in months])
        for k in members
    }


def above(a, b):
    return int(a[0] > b[1]) - int(b[0] > a[1])


def evidence(points, k, s):
    if not points or not s:
        return None
    own = points[k]
    q = 2000**3
    if above(own[2], (q, q)) != s:
        return None
    spread = pace = 0
    for j, theirs in points.items():
        if j == k or above(theirs[0], own[0]) != s:
            continue
        spread += above(theirs[1], own[1]) == s
        pace += above(theirs[2], own[2]) == s
    return {
        "others": len(points) - 1,
        "widening": spread,
        "quarter": pace,
        "opposed": above(own[0], (2000, 2000)) == -s,
    }


def choose(proof, s):
    if proof is None:
        return ""
    widening = 2 * proof["widening"] > proof["others"]
    pace = 2 * proof["quarter"] > proof["others"]
    weak = proof["opposed"]
    if s < 0:
        return "B" if weak and widening else ""
    return "".join(
        a
        for a, ok in zip(
            ARMS, (weak and widening, widening, False, weak, weak and pace), strict=True
        )
        if ok
    )


def cell(points, k, f):
    s = direction(f["J"])
    proof = evidence(points, k, s)
    flags = choose(proof, s)
    values = {**f, **{a: -f["J"] / 2 if a in flags else f["J"] for a in ARMS}}
    signs = {a: direction(x) for a, x in values.items()}
    if any(bool(signs[a]) != bool(s) for a in ARMS):
        raise ValueError("coverage changed")
    return {"forecast_pct": values, "forecast_sign": signs, "spread": proof}


def replay(g, clocks, cal, table, lag):
    tape = []
    early = []
    for i, w in enumerate(g["windows"]):
        months = history(cal, w, lag)
        pools = (
            (MAIN, PEERS) if i < 19 else (g["groups"]["joint"], g["groups"]["market16"])
        )
        points = {}
        for members in pools:
            data = panel(
                table, cal, months, members, date.fromisoformat(w["issued_on"])
            )
            points.update(dict.fromkeys(members, data))
        cells = {}
        for k, r in w["cities"].items():
            c = cell(points[k], k, {a: r["forecast_pct"][a] for a in "NLJ"})
            cells[k] = {
                **c,
                "observed_pct": r["observed_pct"],
                "observed_sign": r["observed_sign"],
            }
        meta = {x: w[x] for x in ("origin", "reference_month", "issued_on")}
        tape.append({**meta, "complete": all(points.values()), "cities": cells})
        if i < 19:
            clock = clocks[i]
            if any(clock[x] != v for x, v in meta.items()):
                raise ValueError("different early clock")
            calls = local(cal, clock, lag)
            more = {k: cell(points[k], k, {"J": x}) for k, x in calls.items()}
            truth = labels(cal, clock)
            for k, c in more.items():
                c.update(observed_pct=truth[k], observed_sign=direction(truth[k]))
                if k in cells and (
                    abs(calls[k] - cells[k]["forecast_pct"]["J"]) > 1e-10
                    or abs(truth[k] - cells[k]["observed_pct"]) > 1e-10
                    or any(
                        c["forecast_sign"][a] != cells[k]["forecast_sign"][a]
                        for a in ARMS
                    )
                ):
                    raise ValueError("different early local scores")
            early.append({**meta, "cities": more})
    return tape, early


def changes(c, a):
    return c["forecast_sign"][a] != c["forecast_sign"]["J"]


def comparison(seq, members):
    subsets: dict[str, list] = {"P": [], "D": [], "PD": []}
    expected = Fraction(0)
    events = []
    for w in seq:
        possible = []
        selected = 0
        for k in members:
            c = w["cities"][k]
            if not changes(c, "C"):
                continue
            possible.append(-c["observed_sign"])
            tag = "".join(a for a in "PD" if changes(c, a))
            if tag:
                subsets[tag].append(c)
                selected += int("P" in tag)
                events.append(
                    {
                        "origin": w["origin"],
                        "city": k,
                        "tag": tag,
                        **c["spread"],
                        "gain": -c["observed_sign"],
                    }
                )
        if possible:
            expected += Fraction(selected * sum(possible), len(possible))
    return {
        "subsets": {k: paired(v, k[0], "J") for k, v in subsets.items()},
        "random_net": float(expected),
        "events": events,
    }
