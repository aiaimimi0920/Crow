"""Path bounds for a single price series, using only links inside its vintage."""

from datetime import date
from fractions import Fraction as Q
from functools import lru_cache
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_flatfill import history

ARMS = "PABCD"
HORIZONS = (1, 3, 6, 9)
SPAN = 18


def shortest(edges, n):
    """Minimum product from the last node. None if any cycle is below one."""
    dist: list[Q | None] = [None] * n
    dist[-1] = Q(1)
    for _ in range(n):
        change = False
        for i, j, cost in edges:
            start, end = dist[i], dist[j]
            if start is not None:
                candidate = start * cost
                if end is None or candidate < end:
                    dist[j] = candidate
                    change = True
        if not change:
            if None in dist:
                raise ValueError("unreachable price month")
            return dist
    return None


def edges(rows):
    out = []
    for j in range(len(rows), 0, -1):
        for lag, tick in zip((1, 12), rows[j - 1], strict=True):
            if j < lag:
                continue
            if type(tick) is not int or tick <= 0:
                raise ValueError("invalid price tick")
            out.append((j, j - lag, Q(2000, 2 * tick - 1)))
            out.append((j - lag, j, Q(2 * tick + 1, 2000)))
    return out


def bounds(rows):
    links = edges(rows)
    inv = shortest(links, len(rows) + 1)
    if inv is None:
        return None
    direct = shortest([(j, i, c) for i, j, c in links], len(rows) + 1)
    if direct is None:
        raise ValueError("inconsistent path reversal")
    return [(1 / x, y) for x, y in zip(inv, direct, strict=True)]


def side(lo, hi):
    if lo > hi:
        raise ValueError("empty bounds")
    return int(lo > 1) - int(hi < 1)


@lru_cache(maxsize=12000)
def certify(rows):
    if len(rows) != SPAN:
        raise ValueError("incomplete 18 month window")
    limits = bounds(rows)
    if limits is None:
        return {"state": "conflict"}
    joint = []
    simple = []
    for h in HORIZONS:
        lo, hi = limits[-1 - h]
        raw = [Q(prod(2 * v[0] + s for v in rows[-h:]), 2000**h) for s in (-1, 1)]
        if not raw[0] <= lo <= hi <= raw[1]:
            raise ValueError("looser than monthly product")
        simple.append(side(*raw))
        joint.append(side(lo, hi))
    return {"state": "ok", "monthly": simple, "joint": joint}


def at(book, m, k, day):
    months = [add_months(m, j) for j in range(1 - SPAN, 1)]
    if months[0] < date(2013, 1, 1):
        return {"state": "short"}
    if any(book[u]["public_by_day"] > day for u in months):
        raise ValueError("future observation")
    return certify(tuple(tuple(book[u]["ticks"][k][:2]) for u in months))


def flags(o, s):
    if not s or o["state"] != "ok":
        return ""
    _, q, _, y = o["joint"]
    _, r, _, b = o["monthly"]
    opposing = y == -s
    new = opposing and not b
    tests = (
        new and q == s,
        opposing and q == s,
        b == -s and r == s,
        new,
        not r and q == -s and y == s,
    )
    return "".join(a for a, ok in zip(ARMS, tests, strict=True) if ok)


def index(books):
    keys = [set(book[date(2013, 1, 1)]["ticks"]) for book in books]
    if keys[0] & keys[1] or list(map(len, keys)) != [52, 16]:
        raise ValueError("different panel")
    return {k: b for b, ks in zip(books, keys, strict=True) for k in ks}


def replay(g, cal, lag, panels):
    tape = []
    for w in g["windows"]:
        m = history(cal, w, lag)[-1]
        cells = {}
        for k, r in w["cities"].items():
            f = {a: r["forecast_pct"][a] for a in "NLJ"}
            evidence = at(panels[k], m, k, w["issued_on"])
            flips = flags(evidence, direction(f["J"]))
            f.update({a: -f["J"] / 2 if a in flips else f["J"] for a in ARMS})
            signs = {a: direction(x) for a, x in f.items()}
            if any(bool(signs[a]) != bool(signs["J"]) for a in ARMS):
                raise ValueError("changed coverage")
            cells[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
                "evidence": evidence,
                "observed_pct": r["observed_pct"],
                "observed_sign": r["observed_sign"],
            }
        tape.append(
            {
                **{x: w[x] for x in ("origin", "reference_month", "issued_on")},
                "cities": cells,
            }
        )
    return tape


def label_audit(seq, panels):
    """Strictly post-scoring: t+6 evidence is not returned to replay."""
    out = []
    for w in seq:
        end = add_months(date.fromisoformat(w["origin"]).replace(day=1), 6)
        if end < date(2013, 1, 1):
            out.extend(["short"] * len(w["cities"]))
            continue
        for k, c in w["cities"].items():
            book = panels[k]
            proof = at(book, end, k, book[end]["public_by_day"])
            state = proof["state"]
            if state == "ok":
                raw, joint = proof["monthly"][2], proof["joint"][2]
                if not joint:
                    state = "ambiguous"
                elif joint != c["observed_sign"]:
                    state = "opposite" if c["observed_sign"] else "flat_to_direction"
                elif raw:
                    state = "already"
                else:
                    state = "confirmed"
            out.append(state)
    return out
