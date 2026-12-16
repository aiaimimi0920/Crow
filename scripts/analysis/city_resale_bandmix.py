"""Identify the envelope of fixed local size-index mixtures using exact clipping."""

from collections import Counter
from fractions import Fraction
from math import gcd

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_yearmean import update

SIMPLEX = ((1, 0, 0), (0, 1, 0), (0, 0, 1))


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def clip(poly, normal):
    """Keep w.normal >= 0. Primitive triples represent w divided by its sum."""
    if not poly or min(normal) >= 0:
        return poly
    out = []
    prev = poly[-1]
    left = dot(prev, normal)
    for curr in poly:
        right = dot(curr, normal)
        if left * right < 0:
            cross = [
                abs(right) * a + abs(left) * b for a, b in zip(prev, curr, strict=True)
            ]
            scale = gcd(*cross)
            out.append(tuple(x // scale for x in cross))
        if right >= 0:
            out.append(curr)
        prev, left = curr, right
    return tuple(dict.fromkeys(out))


def feasible(rows, poly=SIMPLEX):
    for total, values in rows:
        for side in (-1, 1):
            poly = clip(poly, [1 + side * (v - total) for v in values])
            if not poly:
                return ()
    return poly


def envelope(rows):
    if len(rows) != 15 or any(None in values for total, values in rows):
        return {"shape": "missing"}
    poly = feasible(rows[:-3])
    if not poly:
        return {"shape": "empty"}
    new = rows[-3:]
    sums = [sum(col) - 3000 for col in zip(*(v for _, v in new), strict=True)]
    values = [Fraction(dot(w, sums), sum(w)) for w in poly]
    return {
        "shape": "point" if len(poly) == 1 else "segment" if len(poly) == 2 else "area",
        "fits": bool(feasible(new, poly)),
        "range": [str(min(values)), str(max(values))],
        "bands": sums,
        "total": sum(t for t, _ in new) - 3000,
        "free": [sum(op(v) for _, v in new) - 3000 for op in (min, max)],
    }


def flags(j, info):
    if not j or "range" not in info:
        return ""
    signed = [j * Fraction(v) for v in info["range"]]
    robust = 2 * max(signed) < -3
    total = 2 * j * info["total"] < -3
    bands = info["bands"]
    equal = 2 * j * sum(bands) < -9
    majority = sum(2 * j * v < -3 for v in bands) >= 2
    possible = 2 * min(signed) < -3
    free = 2 * min(j * v for v in info["free"]) < -3
    if (robust and not possible) or (possible and not free):
        raise ValueError("inconsistent action sets")
    yes = (
        robust and not total,
        robust,
        equal and not total,
        total,
        majority and not total,
        possible and not total,
        free and not total,
    )
    return "".join(a for a, ok in zip("PABCDVW", yes, strict=True) if ok)


def replay(g, cal, lag, bands, cache):
    out = []
    for i, w in enumerate(g["windows"]):
        m = history(cal, w, lag)[-1]
        dates = [add_months(m, d) for d in range(-14, 1)]
        ready = i >= 19 and all(d in bands for d in dates)
        if ready and max(str(cal[d][0]) for d in dates) > w["issued_on"]:
            raise ValueError("unpublished input")
        cells = {}
        for k, c in w["cities"].items():
            info = {"shape": "missing"}
            if ready:
                if (m, k) not in cache:
                    cache[m, k] = envelope([(cal[d][1][k], bands[d][k]) for d in dates])
                info = cache[m, k]
            cells[k] = {**update(c, flags(c["forecast_sign"]["J"], info)), "mix": info}
        out.append({**w, "plans": {"ready": ready}, "cities": cells})
    return out


def audit(seq, keys):
    shapes: Counter[str] = Counter()
    parts: Counter[str] = Counter()
    for w in seq:
        for k in keys:
            c = w["cities"][k]
            d = c["mix"]
            shapes[d["shape"]] += 1
            if "fits" in d:
                parts["compatible" if d["fits"] else "broken"] += 1
            if "P" in c["flags"]:
                j = c["forecast_sign"]["J"]
                tag = "nominal_opposite" if j * d["total"] < 0 else "hidden"
                parts[tag] += 1
                parts[tag + "_net"] -= j * c["observed_sign"]
    return {"shapes": dict(shapes), "counts": dict(parts)}


def stronger(z):
    h = z["all"]["scores"]
    return all(h["P"]["hits"] > h[a]["hits"] for a in "BD")
