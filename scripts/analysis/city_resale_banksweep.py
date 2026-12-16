"""Keep whole bullish cohorts and remove all targets overlapping the two discoveries."""

from datetime import date

from .city_resale_banklimit import UNIT
from .city_resale_origintrace import apply
from .city_resale_pathbound import partition
from .city_resale_tailturn import summarize
from .city_resale_votetwin import CLOCK


def distance(t):
    d = date.fromisoformat(t)
    return min(abs(12 * (d.year - y) + d.month - m) for y, m in ((2018, 8), (2021, 6)))


def decide(points, peers, pool, own):
    p, d = points["P"], points["D"]
    both = 0 < points["C"] < UNIT
    all_up = p + d == UNIT
    down = all(rank == "HL" for rank, _ in peers.values())
    if not peers or own in peers or not peers.keys() <= pool.keys():
        raise ValueError("unmatched opponents")
    ties = len(pool) - 1 - len(peers)
    price_ties = sum(pool[j] == pool[own] for j in peers)
    if all_up and both != (p > 0 and d > 0):
        raise ValueError("mismatched price ranks")
    flags = (all_up and both, all_up, all_up and both and ties == 0, down and both)
    return {
        "actions": "".join(a for a, yes in zip("PBCD", flags, strict=True) if yes),
        "up": p,
        "weak": d,
        "ties": ties,
        "price_ties": price_ties,
    }


def replay(g, scores, comparisons):
    tape = []
    for w in g["windows"]:
        t = w["origin"]
        match = comparisons[t]
        pool = {k: w["cities"][k]["forecast_pct"]["A"] for k in match}
        if any(f <= 0 for f in pool.values()):
            raise ValueError("unmatched direction")
        rows = {
            k: decide(r["points"], match[k], pool, k)
            for k, r in scores.get(t, {}).items()
        }
        cells = {k: apply(c, rows.get(k)) for k, c in w["cities"].items()}
        tape.append({**{x: w[x] for x in CLOCK}, "cities": cells, "rows": rows})
    return tape


def limit(rows, gain):
    points = [{"up": r["up"], "weak": r["weak"], "net": r[gain]} for r in rows]
    return partition(points, ("up", "weak"), ())


def audit(rows, pooled=False):
    sections = {}
    for name, radius in (("all", -1), ("excluded", 0), ("separate", 5)):
        sub = [r for r in rows if distance(r["origin"]) > radius]
        sections[name] = {
            "n": len(sub),
            "bounds": {gain: limit(sub, gain) for gain in ("net", "adverse")},
            "arms": {a: summarize(sub, a) for a in "PBCD"},
        }
    if pooled:
        sections["years"] = {
            y: limit([r for r in rows if r["origin"][:4] != y], "net")
            for y in sorted({r["origin"][:4] for r in rows})
        }
    return sections
