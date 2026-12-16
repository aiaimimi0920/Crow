"""Annual leadership across matching floor-area bands, restricted to B→L upgrades."""

from datetime import date
from itertools import permutations

from .city_direction import direction
from .city_resale_flatfill import history

ORDERS = tuple("".join(p) for p in permutations("012"))
ARMS = (*"PMAGSCDU", *ORDERS[1:])


def annual(table, city):
    if table is None:
        return None
    pair = [table["ticks"][k][city] for k in ("resale", "new")]
    if any(len(row) != 3 for row in pair):
        raise ValueError("incomplete bands")
    if any(None in cell for row in pair for cell in row):
        return None
    return [[v for _, v in row] for row in pair]


def retained(pair):
    if pair is None:
        return {k: k != "U" for k in ARMS}
    resale, new = pair
    up = [v > 1000 for v in resale]
    edge = [v > u + 1 for v, u in zip(resale, new, strict=True)]
    both = [a and b for a, b in zip(up, edge, strict=True)]
    return {
        "P": all(both),
        "M": sum(both) >= 2,
        "A": all(up),
        "G": all(edge),
        **dict(zip("SCD", both, strict=True)),
        "U": False,
        **{
            order: all(up)
            and all(v > new[int(j)] + 1 for v, j in zip(resale, order, strict=True))
            for order in ORDERS[1:]
        },
    }


def predict(l, upgrade, pair):
    if not upgrade:
        return dict.fromkeys(ARMS, l)
    if direction(l) != 1:
        raise ValueError("expected L upgrade")
    return {a: l if ok else -2 * l for a, ok in retained(pair).items()}


def replay(seq, cal, lag, source, ledger):
    active = {(e["origin"], e["city"]) for e in ledger if "L" in e["flags"]}
    tape = []
    for w in seq:
        keys = {k: w[k] for k in ("origin", "issued_on", "reference_month")}
        month = history(cal, keys, lag)[-1]
        entry = source.get(str(month)[:7])
        if entry and date.fromisoformat(entry["public_by_day"]) != cal[month][0]:
            raise ValueError("mismatched annual release")
        cells = {}
        for k, c in w["cities"].items():
            f = {a: c["forecast_pct"][a] for a in "NL"}
            key = (w["origin"], k)
            upgrade = key in active
            if upgrade:
                active.remove(key)
            pair = annual(entry, k)
            f.update(predict(f["L"], upgrade, pair))
            signs = {a: direction(v) for a, v in f.items()}
            if len(set(map(bool, signs.values()))) != 1:
                raise ValueError("coverage drift")
            cells[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
                "upgrade": upgrade,
                "complete": pair is not None,
                "evidence": pair if upgrade else None,
                "observed_pct": c["observed_pct"],
                "observed_sign": c["observed_sign"],
            }
        tape.append({**keys, "cities": cells})
    if active:
        raise ValueError("unmatched upgrade")
    return tape
